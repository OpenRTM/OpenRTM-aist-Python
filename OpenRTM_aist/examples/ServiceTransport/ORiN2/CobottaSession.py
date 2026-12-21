##
# @file CobottaSession.py
# @brief サービス相互運用のCobotta Sessionを実装する。
#
"""Shared COBOTTA session; COM objects are created and used on one worker."""

from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import PureWindowsPath
import math
import queue
import threading

from OrinPose import CartesianPose, validatePose, toRC8Transform, fromRC8Transform


##
# @if jp
# @class StateError
# @brief 接続状態または模擬運動学の制約に反する操作を表す例外。
# @else
# @brief Provide the State Error implementation.
# @endif
class StateError(RuntimeError):
    pass


##
# @if jp
# @class NoServo
# @brief サーボ投入前の動作要求を表す例外。
# @else
# @brief Provide the No Servo implementation.
# @endif
class NoServo(RuntimeError):
    pass


##
# @if jp
# @class Config
# @brief ORiN2の接続先とロボット名と動作許可を保持する不変設定。
# @else
# @brief Provide the Config implementation.
# @endif
@dataclass(frozen=True)
class Config:
    backend: str
    server: str
    robot: str
    project: str
    allow_motion: bool

    ##
    # @if jp
    # @brief ORiN2の接続先と動作許可設定を読み取り妥当性を検証する。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @return 検証済みの不変接続設定。
    # @exception ValueError 入力の形状、範囲または有限値の条件を満たさない。
    # @else
    # @brief Perform parse for this service adapter.
    # @endif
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


##
# @if jp
# @brief 6軸の関節角をradからdegへ変換し有限値であることを確認する。
# @param values 変換する6軸の関節角（rad）。
# @return degへ変換した6軸の関節角。
# @exception ValueError 入力の形状、範囲または有限値の条件を満たさない。
# @else
# @brief Perform joint Degrees for this service adapter.
# @endif
def jointDegrees(values):
    if len(values) != 6:
        raise ValueError('Expected six joints')
    result = [math.degrees(v) for v in values]
    if not all(math.isfinite(v) for v in result):
        raise ValueError('Invalid joint angle')
    return result


##
# @if jp
# @class MockBackend
# @brief 実機を操作せず移動端点を保持する模擬バックエンド。
# @else
# @brief Provide the Mock Backend implementation.
# @endif
class MockBackend:
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self):
        self.position = [0.] * 6
        self.transform = toRC8Transform(CartesianPose())
        self.joints_known = self.cartesian_known = True

    ##
    # @if jp
    # @brief 模擬バックエンドでは実機を操作せず、この操作は何もしない。
    # @param config 検証済みのORiN2接続設定。
    # @else
    # @brief Keep this mock operation as a no-op without accessing hardware.
    # @endif
    def open(self, config):
        pass

    ##
    # @if jp
    # @brief 模擬バックエンドでは実機を操作せず、この操作は何もしない。
    # @else
    # @brief Keep this mock operation as a no-op without accessing hardware.
    # @endif
    def close(self):
        pass

    ##
    # @if jp
    # @brief 模擬バックエンドでは実機を操作せず、この操作は何もしない。
    # @param on サーボを投入する場合は真。
    # @else
    # @brief Keep this mock operation as a no-op without accessing hardware.
    # @endif
    def servo(self, on):
        pass

    ##
    # @if jp
    # @brief 現在の関節角を取得する（deg）。
    # @return 6軸の関節角（deg）。
    # @else
    # @brief Perform joints for this service adapter.
    # @endif
    def joints(self):
        if not self.joints_known:
            raise StateError('Mock has no inverse kinematics after Cartesian motion')
        return self.position[:]

    ##
    # @if jp
    # @brief 指定した関節角へ絶対PTP移動する。
    # @param degrees 6軸の関節角または相対角度（deg）。
    # @else
    # @brief Perform move for this service adapter.
    # @endif
    def move(self, degrees):
        self.position = list(degrees)
        self.joints_known, self.cartesian_known = True, False

    ##
    # @if jp
    # @brief 現在の関節角に相対変位を加えて移動する。
    # @param delta バックエンドへ渡す6軸の相対関節角（deg）。
    # @else
    # @brief Perform move Relative for this service adapter.
    # @endif
    def moveRelative(self, delta):
        if not self.joints_known:
            raise StateError('Mock joint feedback unavailable after Cartesian motion')
        result = [a+b for a, b in zip(self.position, delta)]
        if not all(math.isfinite(v) for v in result):
            raise ValueError('Relative joint overflow')
        self.position, self.cartesian_known = result, False

    ##
    # @if jp
    # @brief 模擬バックエンドでは実機を操作せず、この操作は何もしない。
    # @param ratio 速度比（%）。
    # @else
    # @brief Keep this mock operation as a no-op without accessing hardware.
    # @endif
    def speed(self, ratio):
        pass

    ##
    # @if jp
    # @brief 模擬バックエンドでは実機を操作せず、この操作は何もしない。
    # @else
    # @brief Keep this mock operation as a no-op without accessing hardware.
    # @endif
    def halt(self):
        pass

    ##
    # @if jp
    # @brief 現在の直交姿勢をSI単位の姿勢オブジェクトで取得する。
    # @return SI単位の直交姿勢。
    # @else
    # @brief Perform cartesian for this service adapter.
    # @endif
    def cartesian(self):
        if not self.cartesian_known:
            raise StateError('Mock has no forward kinematics after joint motion')
        return fromRC8Transform(self.transform)

    ##
    # @if jp
    # @brief 指定した直交姿勢へPTP移動または直線移動する。
    # @param pose 直交姿勢の行列と姿勢フラグ。
    # @param linear 直線移動または直交速度を使用する場合は真。
    # @else
    # @brief Perform move Cartesian for this service adapter.
    # @endif
    def moveCartesian(self, pose, linear):
        self.transform = toRC8Transform(pose)
        self.cartesian_known, self.joints_known = True, False

    ##
    # @if jp
    # @brief 模擬バックエンドでは実機を操作せず、この操作は何もしない。
    # @param ratio 速度比（%）。
    # @else
    # @brief Keep this mock operation as a no-op without accessing hardware.
    # @endif
    def speedCartesian(self, ratio):
        pass


##
# @if jp
# @class CobottaSession
# @brief CommonとMiddleで接続を共有し全操作を専用ワーカーへ集約するセッション。
# @else
# @brief Provide the Cobotta Session implementation.
# @endif
class CobottaSession:
    _sessions = {}
    _pool_lock = threading.RLock()

    ##
    # @if jp
    # @brief 接続設定に対応する共有セッションまたはROS2実行環境を取得する。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform acquire for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param config 検証済みのORiN2接続設定。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 専用ワーカーで定期呼び出しまたは登録された操作を実行する。
    # @else
    # @brief Perform run for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 専用ワーカーへ操作を渡して呼び出し結果を待つ。
    # @param fn 専用ワーカーで実行する関数。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform call for this service adapter.
    # @endif
    def _call(self, fn):
        with self.lock:
            if self.closing:
                raise StateError('Session is closing')
            future = Future()
            self.tasks.put((fn, future))
        return future.result()

    ##
    # @if jp
    # @brief 専用ワーカー上でバックエンドの接続を生成する。
    # @else
    # @brief Perform open for this service adapter.
    # @endif
    def _open(self):
        self.backend = self.backend_factory()
        self.backend.open(self.config)

    ##
    # @if jp
    # @brief 共有資源の利用者を減らし最後の利用者なら終了処理を行う。
    # @else
    # @brief Perform release for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 新規操作を停止して所有する接続と資源を解放する。
    # @else
    # @brief Perform close for this service adapter.
    # @endif
    def close(self):
        ##
        # @if jp
        # @brief 専用ワーカー上でバックエンドを切り離して解放する。
        # @else
        # @brief Perform close backend for this service adapter.
        # @endif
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

    ##
    # @if jp
    # @brief 接続が有効で動作許可が明示されていることを検証する。
    # @else
    # @brief Perform allow for this service adapter.
    # @endif
    def _allow(self):
        if not self.config.allow_motion:
            raise ValueError('allow_motion is false')

    ##
    # @if jp
    # @brief 動作許可、サーボ投入と指定動作の速度設定を検証する。
    # @param linear 直線移動または直交速度を使用する場合は真。
    # @else
    # @brief Perform motion for this service adapter.
    # @endif
    def _motion(self, linear=False):
        self._allow()
        if not self.servo_on:
            raise NoServo('Servo is not enabled by this session')
        if (self.cartesian_speed_ratio if linear else self.speed_ratio) == 0:
            raise ValueError('Set a nonzero speed before moving')

    ##
    # @if jp
    # @brief 必要な制御権を取得してサーボの投入状態を設定する。
    # @param on サーボを投入する場合は真。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform servo for this service adapter.
    # @endif
    def servo(self, on):
        ##
        # @if jp
        # @brief 専用セッションで必要な制御権を取得してサーボの投入状態を設定処理を実行する。
        # @else
        # @brief Execute the operation for servo.
        # @endif
        def operation():
            if on:
                self._allow()
            self.backend.servo(on)
            self.servo_on = on
        return self._call(operation)

    ##
    # @if jp
    # @brief 現在の関節角を取得する（rad）。
    # @return 6軸の関節角（rad）。
    # @else
    # @brief Perform joints for this service adapter.
    # @endif
    def joints(self):
        values = self._call(lambda: self.backend.joints())
        if len(values) != 6 or not all(math.isfinite(v) for v in values):
            raise RuntimeError('Expected six finite feedback joints')
        return [math.radians(v) for v in values]

    ##
    # @if jp
    # @brief radの絶対関節角をdegへ変換して専用ワーカーからPTP移動する。
    # @param radians 6軸の関節角または相対角度（rad）。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform move for this service adapter.
    # @endif
    def move(self, radians):
        values = jointDegrees(radians)
        ##
        # @if jp
        # @brief 専用セッションで指定した関節角へ絶対PTP移動処理を実行する。
        # @else
        # @brief Execute the operation for move.
        # @endif
        def operation():
            self._motion()
            self.backend.move(values)
        return self._call(operation)

    ##
    # @if jp
    # @brief 現在の関節角に相対変位を加えて移動する。
    # @param radians 6軸の関節角または相対角度（rad）。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform move Relative for this service adapter.
    # @endif
    def moveRelative(self, radians):
        values = jointDegrees(radians)
        ##
        # @if jp
        # @brief 専用セッションで現在の関節角に相対変位を加えて移動処理を実行する。
        # @else
        # @brief Execute the operation for move Relative.
        # @endif
        def operation():
            self._motion()
            self.backend.moveRelative(values)
        return self._call(operation)

    ##
    # @if jp
    # @brief 速度比の範囲と接続状態を検証してバックエンドへ設定する。
    # @param ratio 速度比（%）。
    # @param linear 直線移動または直交速度を使用する場合は真。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform speed for this service adapter.
    # @endif
    def _speed(self, ratio, linear):
        if not isinstance(ratio, int) or not 0 <= ratio <= 100:
            raise ValueError('Speed ratio must be 0..100')
        ##
        # @if jp
        # @brief 専用セッションで速度比の範囲と接続状態を検証してバックエンドへ設定処理を実行する。
        # @else
        # @brief Execute the operation for speed.
        # @endif
        def operation():
            self._allow()
            if ratio:
                (self.backend.speedCartesian if linear else self.backend.speed)(ratio)
            if linear:
                self.cartesian_speed_ratio = ratio
            else:
                self.speed_ratio = ratio
        return self._call(operation)

    ##
    # @if jp
    # @brief 関節動作の速度比を設定する。
    # @param ratio 速度比（%）。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform speed for this service adapter.
    # @endif
    def speed(self, ratio):
        return self._speed(ratio, False)

    ##
    # @if jp
    # @brief 直交動作の速度比を設定する。
    # @param ratio 速度比（%）。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform speed Cartesian for this service adapter.
    # @endif
    def speedCartesian(self, ratio):
        return self._speed(ratio, True)

    ##
    # @if jp
    # @brief ロボットの動作を停止する。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform halt for this service adapter.
    # @endif
    def halt(self):
        return self._call(lambda: self.backend.halt())

    ##
    # @if jp
    # @brief 現在の直交姿勢をSI単位の姿勢オブジェクトで取得する。
    # @return SI単位の直交姿勢。
    # @else
    # @brief Perform cartesian for this service adapter.
    # @endif
    def cartesian(self):
        return self._call(lambda: self.backend.cartesian())

    ##
    # @if jp
    # @brief 指定した直交姿勢へPTP移動または直線移動する。
    # @param pose 直交姿勢の行列と姿勢フラグ。
    # @param linear 直線移動または直交速度を使用する場合は真。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform move Cartesian for this service adapter.
    # @endif
    def moveCartesian(self, pose, linear):
        validatePose(pose)
        ##
        # @if jp
        # @brief 専用セッションで指定した直交姿勢へPTP移動または直線移動処理を実行する。
        # @else
        # @brief Execute the operation for move Cartesian.
        # @endif
        def operation():
            self._motion(linear)
            self.backend.moveCartesian(pose, linear)
        return self._call(operation)

    ##
    # @if jp
    # @brief 6軸のホーム関節角を検証して保持する。
    # @param radians 6軸の関節角または相対角度（rad）。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform set Home for this service adapter.
    # @endif
    def setHome(self, radians):
        jointDegrees(radians)
        values = list(radians)
        return self._call(lambda: setattr(self, 'home_position', values))

    ##
    # @if jp
    # @brief 設定済みのホーム関節角を取得する。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform home for this service adapter.
    # @endif
    def home(self):
        ##
        # @if jp
        # @brief 専用セッションで設定済みのホーム関節角を取得処理を実行する。
        # @return 呼び出し先の操作結果または検証用の生成物。
        # @else
        # @brief Execute the operation for home.
        # @endif
        def operation():
            if self.home_position is None:
                raise StateError('Set home before reading or moving to it')
            return self.home_position[:]
        return self._call(operation)

    ##
    # @if jp
    # @brief 保持しているホーム関節角へ移動する。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform go Home for this service adapter.
    # @endif
    def goHome(self):
        ##
        # @if jp
        # @brief 専用セッションで保持しているホーム関節角へ移動処理を実行する。
        # @else
        # @brief Execute the operation for go Home.
        # @endif
        def operation():
            if self.home_position is None:
                raise StateError('Set home before moving to it')
            self._motion()
            self.backend.move(jointDegrees(self.home_position))
        return self._call(operation)
