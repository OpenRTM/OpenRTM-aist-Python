"""Shared COBOTTA session; COM objects are created and used on one worker."""

from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import PureWindowsPath
import math
import queue
import threading

from OrinPose import CartesianPose, validatePose, toRC8Transform, fromRC8Transform


class StateError(RuntimeError):
    pass


class NoServo(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    backend: str
    server: str
    robot: str
    project: str
    allow_motion: bool

    @classmethod
    def parse(cls, properties):
        backend = properties.getProperty('service.orin.backend', 'cao')
        server = properties.getProperty('service.orin.server')
        project = properties.getProperty('service.orin.project')
        robot = properties.getProperty('service.orin.robot', 'Arm')
        allow = properties.getProperty('service.orin.allow_motion', 'false')
        if backend not in ('cao', 'mock') or allow not in ('true', 'false'):
            raise ValueError('Invalid backend or allow_motion')
        if not robot or (backend == 'cao' and not server and not project):
            raise ValueError('Specify a server or VRC project, and robot')
        if server and project:
            raise ValueError('Specify either server or VRC project')
        if project and (any(c in project for c in '{};\r\n')
                        or PureWindowsPath(project).suffix.lower() != '.wpj'
                        or not PureWindowsPath(project).is_absolute()
                        or not PureWindowsPath(project).drive.endswith(':')):
            raise ValueError('Specify an absolute local Windows .wpj project path')
        if any(c in server for c in ';=,\r\n'):
            raise ValueError('Invalid server address')
        return cls(backend, server, robot, project, allow == 'true')


def jointDegrees(values):
    if len(values) != 6:
        raise ValueError('Expected six joints')
    result = [math.degrees(v) for v in values]
    if not all(math.isfinite(v) for v in result):
        raise ValueError('Invalid joint angle')
    return result


class MockBackend:
    def __init__(self):
        self.position = [0.] * 6
        self.transform = toRC8Transform(CartesianPose())
        self.joints_known = self.cartesian_known = True

    def open(self, config):
        pass

    def close(self):
        pass

    def servo(self, on):
        pass

    def joints(self):
        if not self.joints_known:
            raise StateError('Mock has no inverse kinematics after Cartesian motion')
        return self.position[:]

    def move(self, degrees):
        self.position = list(degrees)
        self.joints_known, self.cartesian_known = True, False

    def moveRelative(self, delta):
        if not self.joints_known:
            raise StateError('Mock joint feedback unavailable after Cartesian motion')
        result = [a+b for a, b in zip(self.position, delta)]
        if not all(math.isfinite(v) for v in result):
            raise ValueError('Relative joint overflow')
        self.position, self.cartesian_known = result, False

    def speed(self, ratio):
        pass

    def halt(self):
        pass

    def cartesian(self):
        if not self.cartesian_known:
            raise StateError('Mock has no forward kinematics after joint motion')
        return fromRC8Transform(self.transform)

    def moveCartesian(self, pose, linear):
        self.transform = toRC8Transform(pose)
        self.cartesian_known, self.joints_known = True, False

    def speedCartesian(self, ratio):
        pass


class CobottaSession:
    _sessions = {}
    _pool_lock = threading.RLock()

    @classmethod
    def acquire(cls, properties):
        config = Config.parse(properties)
        key = (config.backend, config.server, config.robot, config.project)
        with cls._pool_lock:
            session = cls._sessions.get(key)
            if session is None:
                session = cls(config)
                cls._sessions[key] = session
            elif session.config.allow_motion != config.allow_motion:
                raise ValueError('Conflicting allow_motion for shared session')
            session.users += 1
            return session

    def __init__(self, config):
        self.config, self.users = config, 0
        if config.backend == 'mock':
            self.backend_factory = MockBackend
        else:
            from CaoBackend import CaoBackend
            self.backend_factory = CaoBackend.prepare()
        self.servo_on = False
        self.speed_ratio = self.cartesian_speed_ratio = 0
        self.home_position = None
        self.backend = None
        self.tasks = queue.Queue()
        self.lock = threading.Lock()
        self.closing = False
        self.worker = threading.Thread(target=self._run, name='OpenRTM-CAO', daemon=True)
        self.worker.start()
        try:
            self._call(self._open)
        except Exception:
            self.close()
            raise

    def _run(self):
        while True:
            task = self.tasks.get()
            if task is None:
                return
            fn, future = task
            try:
                future.set_result(fn())
            except Exception as exc:
                future.set_exception(exc)

    def _call(self, fn):
        with self.lock:
            if self.closing:
                raise StateError('Session is closing')
            future = Future()
            self.tasks.put((fn, future))
        return future.result()

    def _open(self):
        self.backend = self.backend_factory()
        self.backend.open(self.config)

    def release(self):
        cls = type(self)
        key = (self.config.backend, self.config.server, self.config.robot, self.config.project)
        with cls._pool_lock:
            if self.users <= 0:
                return
            self.users -= 1
            if self.users == 0:
                cls._sessions.pop(key, None)
                self.close()

    def close(self):
        def close_backend():
            if self.backend is not None:
                try:
                    self.backend.close()
                finally:
                    self.backend = None
        with self.lock:
            if self.closing:
                return
            self.closing = True
            future = Future()
            self.tasks.put((close_backend, future))
            self.tasks.put(None)
        try:
            future.result()
        finally:
            self.worker.join()

    def _allow(self):
        if not self.config.allow_motion:
            raise ValueError('allow_motion is false')

    def _motion(self, linear=False):
        self._allow()
        if not self.servo_on:
            raise NoServo('Servo is not enabled by this session')
        if (self.cartesian_speed_ratio if linear else self.speed_ratio) == 0:
            raise ValueError('Set a nonzero speed before moving')

    def servo(self, on):
        def operation():
            if on:
                self._allow()
            self.backend.servo(on)
            self.servo_on = on
        return self._call(operation)

    def joints(self):
        values = self._call(lambda: self.backend.joints())
        if len(values) != 6 or not all(math.isfinite(v) for v in values):
            raise RuntimeError('Expected six finite feedback joints')
        return [math.radians(v) for v in values]

    def move(self, radians):
        values = jointDegrees(radians)
        def operation():
            self._motion()
            self.backend.move(values)
        return self._call(operation)

    def moveRelative(self, radians):
        values = jointDegrees(radians)
        def operation():
            self._motion()
            self.backend.moveRelative(values)
        return self._call(operation)

    def _speed(self, ratio, linear):
        if not isinstance(ratio, int) or not 0 <= ratio <= 100:
            raise ValueError('Speed ratio must be 0..100')
        def operation():
            self._allow()
            if ratio:
                (self.backend.speedCartesian if linear else self.backend.speed)(ratio)
            if linear:
                self.cartesian_speed_ratio = ratio
            else:
                self.speed_ratio = ratio
        return self._call(operation)

    def speed(self, ratio):
        return self._speed(ratio, False)

    def speedCartesian(self, ratio):
        return self._speed(ratio, True)

    def halt(self):
        return self._call(lambda: self.backend.halt())

    def cartesian(self):
        return self._call(lambda: self.backend.cartesian())

    def moveCartesian(self, pose, linear):
        validatePose(pose)
        def operation():
            self._motion(linear)
            self.backend.moveCartesian(pose, linear)
        return self._call(operation)

    def setHome(self, radians):
        jointDegrees(radians)
        values = list(radians)
        return self._call(lambda: setattr(self, 'home_position', values))

    def home(self):
        def operation():
            if self.home_position is None:
                raise StateError('Set home before reading or moving to it')
            return self.home_position[:]
        return self._call(operation)

    def goHome(self):
        def operation():
            if self.home_position is None:
                raise StateError('Set home before moving to it')
            self._motion()
            self.backend.move(jointDegrees(self.home_position))
        return self._call(operation)
