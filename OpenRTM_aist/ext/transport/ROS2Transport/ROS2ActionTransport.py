"""Typed action clients for the CorbaPort service transport factories.

The IDL and factory keys match the C++ ROS2FibonacciActionTransport example.
ROS callbacks only enqueue notifications; RTC code runs on a separate worker.
"""

from collections import deque
import logging
import threading
import uuid

from omniORB import CORBA
import OpenRTM_aist as rtm
from .ROS2ServiceTransport import _Runtime

_log = logging.getLogger(__name__)
_sessions = {}
_sessions_lock = threading.RLock()


def _wait(future, timeout):
    ready = threading.Event()
    future.add_done_callback(lambda _: ready.set())
    if not ready.wait(timeout):
        raise CORBA.TIMEOUT()
    try:
        value = future.result()
        if value is None:
            raise CORBA.COMM_FAILURE()
        return value
    except CORBA.Exception:
        raise
    except Exception as exc:
        raise CORBA.COMM_FAILURE() from exc


class FibonacciTraits:
    operation = 'send_goal'

    @staticmethod
    def action_type():
        from action_tutorials_interfaces.action import Fibonacci
        return Fibonacci

    valid_goal = staticmethod(lambda value: 1 <= value <= 46)
    goal = staticmethod(lambda action, value: action.Goal(order=value))
    feedback = staticmethod(lambda value: list(value.partial_sequence))
    result = staticmethod(lambda value: list(value.sequence))
    valid_feedback = valid_result = staticmethod(lambda value: len(value) <= 47)


class RotateAbsoluteTraits:
    operation = 'rotate'

    @staticmethod
    def action_type():
        from turtlesim.action import RotateAbsolute
        return RotateAbsolute

    @staticmethod
    def valid_goal(value):
        import math
        return math.isfinite(value)

    goal = staticmethod(lambda action, value: action.Goal(theta=value))
    feedback = staticmethod(lambda value: value.remaining)
    result = staticmethod(lambda value: value.delta)
    valid_feedback = valid_result = staticmethod(lambda value: True)


class _Pending:
    def __init__(self):
        self.goal_id = uuid.uuid4().hex
        self.uuid_bytes = bytes.fromhex(self.goal_id)
        self.handle = None
        self.live = True
        self.done = False
        self.terminal = False


def _callback_group():
    from rclpy.callback_groups import CallbackGroup

    class ActionCallbacks(CallbackGroup):
        """Drain native action callbacks before destroying their waitable."""

        def __init__(self):
            super().__init__()
            self.condition = threading.Condition()
            self.accepting = True
            self.running = False

        def can_execute(self, entity):
            with self.condition:
                return self.accepting and not self.running

        def beginning_execution(self, entity):
            with self.condition:
                if not self.accepting or self.running:
                    return False
                self.running = True
                return True

        def ending_execution(self, entity):
            with self.condition:
                self.running = False
                self.condition.notify_all()

        def stop(self):
            with self.condition:
                self.accepting = False
                self.condition.wait_for(lambda: not self.running)

    return ActionCallbacks()


class _Session:
    def __init__(self, endpoint, traits=None):
        traits = traits or FibonacciTraits
        self.traits = traits
        from rclpy.action import ActionClient

        self.action_type = traits.action_type()
        self.lock = threading.Condition(threading.RLock())
        self.commands = threading.RLock()
        self.claims = set()
        self.active = False
        self.target = self.pending = self.worker = None
        self.queue = deque()
        self.runtime = _Runtime.acquire()
        try:
            self.callbacks = _callback_group()
            self.client = ActionClient(self.runtime.node, self.action_type, endpoint,
                                       callback_group=self.callbacks)
        except Exception:
            self.runtime.release()
            raise

    def start(self, target):
        with self.commands, self.lock:
            if self.active:
                return False
            self.target = target
            self.active = True
            self.worker = threading.Thread(target=self._dispatch,
                                           name='OpenRTM-ROS2-action-notifications', daemon=True)
            try:
                self.worker.start()
            except Exception:
                self.active = False
                self.target = self.worker = None
                raise
        return True

    @staticmethod
    def _cancel_best_effort(handle):
        if handle is not None:
            try:
                handle.cancel_goal_async()
            except Exception:
                _log.debug('Action cancellation during cleanup failed', exc_info=True)

    def stop(self):
        with self.commands:
            with self.lock:
                self.active = False
                self.queue.clear()
                pending, self.pending = self.pending, None
                if pending is not None:
                    pending.live = False
                worker = self.worker
                self.lock.notify_all()
            if pending is not None and not pending.done:
                self._cancel_best_effort(pending.handle)
        # A running RTC callback may call Commands: do not hold commands here.
        if worker is threading.current_thread():
            raise RuntimeError('An action notification must not stop its own port')
        if worker is not None:
            worker.join()
        with self.lock:
            self.target = self.worker = None

    def close(self):
        self.stop()
        try:
            self.callbacks.stop()
            self.client.destroy()
        finally:
            self.runtime.release()

    def _accepted(self, pending, future):
        try:
            handle = future.result()
            if handle is None or not handle.accepted:
                return
            with self.lock:
                pending.handle = handle
                live = self.active and self.pending is pending and pending.live
            if not live:
                self._cancel_best_effort(handle)
        except Exception:
            _log.exception('Action goal acceptance callback failed')

    def send(self, order, timeout):
        from unique_identifier_msgs.msg import UUID

        if not self.traits.valid_goal(order):
            raise CORBA.BAD_PARAM()
        with self.commands:
            with self.lock:
                if not self.active:
                    raise CORBA.BAD_INV_ORDER()
                if self.pending is not None and not self.pending.done:
                    raise CORBA.TRANSIENT()
                current = self.pending = _Pending()
            try:
                if not self.client.wait_for_server(timeout_sec=timeout):
                    raise CORBA.TRANSIENT()
                future = self.client.send_goal_async(
                    self.traits.goal(self.action_type, order),
                    feedback_callback=lambda msg: self._feedback(current, msg),
                    goal_uuid=UUID(uuid=list(current.uuid_bytes)))
                future.add_done_callback(lambda done: self._accepted(current, done))
                handle = _wait(future, timeout)
                if not handle.accepted:
                    raise CORBA.BAD_PARAM()
                with self.lock:
                    current.handle = handle
                handle.get_result_async().add_done_callback(
                    lambda done: self._result(current, done))
                return current.goal_id
            except Exception as exc:
                with self.lock:
                    current.live = False
                    current.done = True
                self._cancel_best_effort(current.handle)
                if isinstance(exc, CORBA.Exception):
                    raise
                _log.exception('Action goal submission failed')
                raise CORBA.COMM_FAILURE() from exc

    def cancel(self, goal_id, timeout):
        with self.commands:
            with self.lock:
                current = self.pending
                if (not self.active or current is None or current.done
                        or current.goal_id != goal_id):
                    return False
                handle = current.handle
            try:
                response = _wait(handle.cancel_goal_async(), timeout)
                if len(response.goals_canceling) > 1024:
                    raise CORBA.MARSHAL()
                return response.return_code == 0 and any(
                    bytes(goal.goal_id.uuid) == current.uuid_bytes
                    for goal in response.goals_canceling)
            except CORBA.Exception:
                raise
            except Exception as exc:
                raise CORBA.COMM_FAILURE() from exc

    def _enqueue(self, pending, operation, *args):
        with self.lock:
            if (not self.active or self.pending is not pending or not pending.live
                    or pending.done or pending.terminal):
                return
            if operation == 'result':
                pending.terminal = True
            self.queue.append((pending, operation, args))
            self.lock.notify()

    def _feedback(self, pending, message):
        values = self.traits.feedback(message.feedback)
        if bytes(message.goal_id.uuid) != pending.uuid_bytes or not self.traits.valid_feedback(values):
            return
        self._enqueue(pending, 'feedback', values)

    def _result(self, pending, future):
        try:
            response = future.result()
            values = self.traits.result(response.result)
            if not self.traits.valid_result(values):
                raise CORBA.MARSHAL()
            self._enqueue(pending, 'result', response.status, values)
        except Exception:
            _log.exception('Action result reception failed')

    def _dispatch(self):
        while True:
            with self.lock:
                self.lock.wait_for(lambda: not self.active or self.queue)
                if not self.active:
                    return
                pending, operation, args = self.queue.popleft()
                if operation == 'result':
                    pending.done = True
                target = self.target
            try:
                getattr(target, operation)(pending.goal_id, *args)
            except Exception:
                _log.exception('Action RTC notification failed')


def _claim(properties, kind, traits=None):
    endpoint = properties.getProperty('service.endpoint')
    pair = properties.getProperty('service.action_pair')
    if not endpoint.startswith('/') or not pair:
        raise CORBA.BAD_PARAM()
    key = (pair, endpoint) if traits is None else (traits, pair, endpoint)
    with _sessions_lock:
        session = _sessions.get(key)
        if session is None:
            session = _Session(endpoint) if traits is None else _Session(endpoint, traits)
            _sessions[key] = session
        if kind in session.claims:
            raise CORBA.BAD_PARAM()
        session.claims.add(kind)
    return key, session


def _release(key, session, kind):
    with _sessions_lock:
        session.claims.remove(kind)
        if not session.claims:
            del _sessions[key]
            session.close()


class _Provider(rtm.ServiceProviderBase):
    def __init__(self, skeleton, traits=None):
        super().__init__()
        self.skeleton = skeleton
        self.traits = traits
        self.session = None

    def __del__(self):
        self.shutdown()

    def init(self, properties):
        self.shutdown()
        try:
            text = properties.getProperty('service.timeout_ms', '5000')
            if not text.isascii() or not text.isdigit() or not 1 <= int(text) <= 60000:
                return False
            timeout = int(text) / 1000.0
            self.key, self.session = _claim(properties, 'commands', self.traits)
            session = self.session

            class Commands(self.skeleton):
                def send_goal(self, order):
                    return session.send(order, timeout)

                def cancel(self, goal_id):
                    return session.cancel(goal_id, timeout)

            if self.traits is not None and self.traits.operation != 'send_goal':
                setattr(Commands, self.traits.operation, Commands.send_goal)
            self.activateServant(Commands())
            return True
        except Exception:
            self.shutdown()
            return False

    def shutdown(self):
        session, self.session = self.session, None
        try:
            if session is not None:
                session.stop()
            super().shutdown()
        finally:
            if session is not None:
                _release(self.key, session, 'commands')


class _Consumer(rtm.ServiceConsumerBase):
    def __init__(self, interface, traits=None):
        super().__init__(interface)
        self.traits = traits
        self.session = None

    def __del__(self):
        self.shutdown()

    def init(self, target, properties):
        self.shutdown()
        try:
            if not self.bindTarget(target):
                return False
            self.key, self.session = _claim(properties, 'notifications', self.traits)
            return True
        except Exception:
            self.shutdown()
            return False

    def activate(self):
        return self.session is not None and self.session.start(self.target())

    def deactivate(self):
        if self.session is not None:
            self.session.stop()

    def shutdown(self):
        session = self.session
        try:
            super().shutdown()
        finally:
            self.session = None
            if session is not None:
                _release(self.key, session, 'notifications')


def ROS2FibonacciActionTransportInit(manager=None):
    import FibonacciAction_idl  # noqa: F401: register the example IDL
    import ROS2ActionInterop
    import ROS2ActionInterop__POA

    rtm.ServiceProviderFactory.instance().addFactory(
        'ros2_action:ROS2ActionInterop::FibonacciCommands',
        lambda: _Provider(ROS2ActionInterop__POA.FibonacciCommands))
    rtm.ServiceConsumerFactory.instance().addFactory(
        'ros2_action:ROS2ActionInterop::FibonacciNotifications',
        lambda: _Consumer(ROS2ActionInterop.FibonacciNotifications))


def ROS2RotateAbsoluteActionTransportInit(manager=None):
    import RotateAbsoluteAction_idl  # noqa: F401
    import ROS2ActionInterop
    import ROS2ActionInterop__POA

    rtm.ServiceProviderFactory.instance().addFactory(
        'ros2_action:ROS2ActionInterop::RotateCommands',
        lambda: _Provider(ROS2ActionInterop__POA.RotateCommands, RotateAbsoluteTraits))
    rtm.ServiceConsumerFactory.instance().addFactory(
        'ros2_action:ROS2ActionInterop::RotateNotifications',
        lambda: _Consumer(ROS2ActionInterop.RotateNotifications, RotateAbsoluteTraits))


ActionSession = _Session
ActionProvider = _Provider
ActionConsumer = _Consumer
