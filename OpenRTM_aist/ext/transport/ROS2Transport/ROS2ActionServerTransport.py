"""ROS2 action server endpoints forwarding goal decisions to an RTC provider."""

import threading
from collections import OrderedDict
from types import SimpleNamespace

from omniORB import CORBA
import OpenRTM_aist as rtm
from .ROS2ServiceTransport import _Runtime, _Calls

_sessions = {}
_registry_lock = threading.RLock()


def _callbacks():
    from rclpy.callback_groups import CallbackGroup

    class Calls(CallbackGroup):
        def __init__(self):
            super().__init__()
            self.condition = threading.Condition()
            self.active, self.count = True, 0

        def can_execute(self, entity):
            with self.condition:
                return self.active

        def beginning_execution(self, entity):
            with self.condition:
                if not self.active:
                    return False
                self.count += 1
                return True

        def ending_execution(self, entity):
            with self.condition:
                self.count -= 1
                self.condition.notify_all()

        def stop(self):
            with self.condition:
                self.active = False
                self.condition.wait_for(lambda: self.count == 0)

    return Calls()


class FibonacciServerTraits:
    @staticmethod
    def action_type():
        from action_tutorials_interfaces.action import Fibonacci
        return Fibonacci

    valid_goal = staticmethod(lambda value: 1 <= value.order <= 46)
    accept = staticmethod(lambda target, goal_id, value: target.accept(goal_id, value.order))
    feedback = staticmethod(lambda action, values: action.Feedback(partial_sequence=values))
    result = staticmethod(lambda action, values: action.Result(sequence=values))
    valid_values = staticmethod(lambda values: len(values) <= 47)


class ServerSession:
    def __init__(self, endpoint, traits=FibonacciServerTraits):
        self.endpoint, self.traits = endpoint, traits
        self.lock = threading.RLock()
        self.serial = threading.RLock()
        self.active = False
        self.target = self.runtime = None
        self.claims = set()
        self.entries = OrderedDict()
        self.services = []
        self.publishers = []

    def start(self, target):
        from action_msgs.msg import GoalStatusArray
        from action_msgs.srv import CancelGoal
        from rclpy.qos import QoSProfile, DurabilityPolicy

        with self.serial:
            if self.active:
                return False
            try:
                self.action = self.traits.action_type()
                self.runtime = _Runtime.acquire()
                node = self.runtime.node
                self.calls = _Calls()
                self.callbacks = _callbacks()
                self.target = target
                self.feedback_pub = node.create_publisher(
                    self.action.Impl.FeedbackMessage, self.endpoint + '/_action/feedback', 10)
                self.publishers.append(self.feedback_pub)
                self.status_pub = node.create_publisher(
                    GoalStatusArray, self.endpoint + '/_action/status',
                    QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
                self.publishers.append(self.status_pub)
                for suffix, service_type, callback in (
                    ('send_goal', self.action.Impl.SendGoalService, self._goal),
                    ('get_result', self.action.Impl.GetResultService, self._get_result),
                        ('cancel_goal', CancelGoal, self._cancel)):
                    self.services.append(node.create_service(
                        service_type, self.endpoint + '/_action/' + suffix,
                        callback, callback_group=self.callbacks))
                self.active = True
                return True
            except Exception:
                self.stop()
                return False

    def _status(self):
        from action_msgs.msg import GoalStatus, GoalStatusArray
        self.status_pub.publish(GoalStatusArray(status_list=[
            GoalStatus(goal_info=item.info, status=item.status)
            for item in self.entries.values()]))

    def _goal(self, request, response):
        from action_msgs.msg import GoalInfo
        from rclpy.task import Future

        with self.serial:
            with self.lock:
                key = bytes(request.goal_id.uuid).hex()
                if (not self.active or key in self.entries
                        or any(item.status < 4 for item in self.entries.values())
                        or not self.traits.valid_goal(request.goal)):
                    return response
                if len(self.entries) >= 128:
                    self.entries.popitem(last=False)
                stamp = self.runtime.node.get_clock().now().to_msg()
                entry = SimpleNamespace(info=GoalInfo(goal_id=request.goal_id, stamp=stamp),
                                        status=1, values=[], future=Future())
                self.entries[key] = entry
            try:
                accepted = self.traits.accept(self.target, key, request.goal)
            except Exception:
                accepted = False
            with self.lock:
                if not accepted:
                    del self.entries[key]
                    return response
                if entry.status == 1:
                    entry.status = 2
                response.accepted, response.stamp = True, stamp
                self._status()
                return response

    async def _get_result(self, request, response):
        with self.lock:
            entry = self.entries.get(bytes(request.goal_id.uuid).hex()) if self.active else None
            if entry is None:
                return response
            self.calls.enter()
        try:
            await entry.future
            response.status = entry.status
            response.result = self.traits.result(self.action, entry.values)
            return response
        finally:
            self.calls.leave()

    def _cancel(self, request, response):
        with self.serial:
            with self.lock:
                if not self.active:
                    return response
                key = bytes(request.goal_info.goal_id.uuid).hex()
                all_goals = not any(request.goal_info.goal_id.uuid)
                stamp = request.goal_info.stamp
                timed = bool(stamp.sec or stamp.nanosec)
                found = self.entries.get(key)
                if not all_goals and not timed:
                    if found is None:
                        response.return_code = 2
                    elif found.status >= 4:
                        response.return_code = 3
                selected = []
                for candidate, item in self.entries.items():
                    before = (item.info.stamp.sec, item.info.stamp.nanosec) <= (stamp.sec, stamp.nanosec)
                    matches = (all_goals and not timed) or candidate == key or (timed and before)
                    if item.status < 4 and matches:
                        selected.append((candidate, item))
            for key, item in selected:
                try:
                    accepted = self.target.cancel(key)
                except Exception:
                    accepted = False
                if accepted:
                    with self.lock:
                        if item.status < 4:
                            item.status = 3
                        response.goals_canceling.append(item.info)
            if selected and not response.goals_canceling:
                response.return_code = 1
            with self.lock:
                self._status()
            return response

    def notify(self, key, values, status=None):
        if (status is not None and status not in (4, 5, 6)) or not self.traits.valid_values(values):
            raise CORBA.BAD_PARAM()
        with self.lock:
            entry = self.entries.get(key)
            if not self.active or entry is None or entry.status >= 4:
                raise CORBA.BAD_INV_ORDER()
            if status is None:
                message = self.action.Impl.FeedbackMessage(
                    goal_id=entry.info.goal_id, feedback=self.traits.feedback(self.action, values))
                self.feedback_pub.publish(message)
            else:
                # Validate conversion before committing the terminal state.
                self.traits.result(self.action, values)
                entry.status, entry.values = status, list(values)
                entry.future.set_result(True)
                self._status()

    def stop(self):
        with self.serial:
            with self.lock:
                self.active = False
                active = [(key, item) for key, item in self.entries.items() if item.status < 4]
            for key, item in active:
                try:
                    self.target.cancel(key)
                except Exception:
                    pass
                with self.lock:
                    item.status, item.values = 6, []
                    item.future.set_result(True)
            runtime = self.runtime
            if runtime is None:
                return
        # Do not hold serial: admitted requests must finish and send replies.
        self.callbacks.stop()
        self.calls.stop()
        for service in self.services:
            runtime.node.destroy_service(service)
        for publisher in self.publishers:
            runtime.node.destroy_publisher(publisher)
        self.services.clear()
        self.publishers.clear()
        self.entries.clear()
        self.target = self.runtime = None
        runtime.release()


def _claim(properties, role, traits=FibonacciServerTraits):
    endpoint, pair = properties.getProperty('service.endpoint'), properties.getProperty('service.action_pair')
    if not endpoint.startswith('/') or not pair:
        raise CORBA.BAD_PARAM()
    key = (traits, pair, endpoint)
    with _registry_lock:
        state = _sessions.get(key)
        if state is None:
            state = _sessions[key] = ServerSession(endpoint, traits)
        if role in state.claims:
            raise CORBA.BAD_PARAM()
        state.claims.add(role)
        return key, state


def _release(key, state, role):
    with _registry_lock:
        state.claims.remove(role)
        if not state.claims:
            state.stop()
            del _sessions[key]


class ServerProvider(rtm.ServiceProviderBase):
    def __init__(self, skeleton, traits=FibonacciServerTraits):
        super().__init__()
        self.skeleton, self.state = skeleton, None
        self.traits = traits

    def __del__(self):
        self.shutdown()

    def init(self, properties):
        self.shutdown()
        try:
            self.key, self.state = _claim(properties, 'notifications', self.traits)
            state = self.state

            class Notifications(self.skeleton):
                def feedback(self, goal_id, values):
                    state.notify(goal_id, values)

                def result(self, goal_id, status, values):
                    state.notify(goal_id, values, status)

            self.activateServant(Notifications())
            return True
        except Exception:
            self.shutdown()
            return False

    def shutdown(self):
        state, self.state = self.state, None
        if state is not None:
            state.stop()
        super().shutdown()
        if state is not None:
            _release(self.key, state, 'notifications')


class ServerConsumer(rtm.ServiceConsumerBase):
    def __init__(self, interface, traits=FibonacciServerTraits):
        super().__init__(interface)
        self.traits = traits
        self.state = None

    def __del__(self):
        self.shutdown()

    def init(self, target, properties):
        self.shutdown()
        try:
            if not self.bindTarget(target):
                return False
            self.key, self.state = _claim(properties, 'commands', self.traits)
            return True
        except Exception:
            self.shutdown()
            return False

    def activate(self):
        return self.state is not None and self.state.start(self.target())

    def deactivate(self):
        if self.state is not None:
            self.state.stop()

    def shutdown(self):
        state = self.state
        super().shutdown()
        self.state = None
        if state is not None:
            _release(self.key, state, 'commands')


def ROS2FibonacciActionServerTransportInit(manager=None):
    import FibonacciAction_idl  # noqa: F401
    import ROS2ActionInterop
    import ROS2ActionInterop__POA
    rtm.ServiceProviderFactory.instance().addFactory(
        'ros2_action_server:ROS2ActionInterop::FibonacciNotifications',
        lambda: ServerProvider(ROS2ActionInterop__POA.FibonacciNotifications))
    rtm.ServiceConsumerFactory.instance().addFactory(
        'ros2_action_server:ROS2ActionInterop::FibonacciServerCommands',
        lambda: ServerConsumer(ROS2ActionInterop.FibonacciServerCommands))
