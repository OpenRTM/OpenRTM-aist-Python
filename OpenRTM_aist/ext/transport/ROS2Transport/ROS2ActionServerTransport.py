##
# @file ROS2ActionServerTransport.py
# @brief RTCをROS2アクションサーバーとして公開する共通アダプター。
#
"""ROS2 action server endpoints forwarding goal decisions to an RTC provider."""

import threading
from collections import OrderedDict
from types import SimpleNamespace

from omniORB import CORBA
import OpenRTM_aist as rtm
from .ROS2ServiceTransport import _Runtime, _Calls

_sessions = {}
_registry_lock = threading.RLock()


##
# @if jp
# @brief サーバーの応答送信まで追跡するコールバック群を生成する
# @return 応答送信の完了を追跡するコールバック群。
# @else
# @brief Create callback admission tracking for server shutdown.
# @endif
def _callbacks():
    from rclpy.callback_groups import CallbackGroup

    ##
    # @if jp
    # @class Calls
    # @brief サーバーの処理中コールバックと応答送信の完了を追跡する
    # @else
    # @brief Track active server callbacks through response transmission.
    # @endif
    class Calls(CallbackGroup):
        ##
        # @if jp
        # @brief 状態と通信資源の所有情報を初期化する
        # @else
        # @brief Initialize the instance state and resource ownership.
        # @endif
        def __init__(self):
            super().__init__()
            self.condition = threading.Condition()
            self.active, self.count = True, 0

        ##
        # @if jp
        # @brief コールバックの実行が許可されているか判定する
        # @param entity rclpyが実行可否を確認する通信エンティティ
        # @return コールバックの実行を許可する場合は真。
        # @else
        # @brief Check whether a callback may execute.
        # @endif
        def can_execute(self, entity):
            with self.condition:
                return self.active

        ##
        # @if jp
        # @brief 受付状態を確認して処理中コールバックを登録する
        # @param entity rclpyが実行可否を確認する通信エンティティ
        # @return コールバックを受け付けた場合は真。
        # @else
        # @brief Admit a callback and track its execution.
        # @endif
        def beginning_execution(self, entity):
            with self.condition:
                if not self.active:
                    return False
                self.count += 1
                return True

        ##
        # @if jp
        # @brief 処理中コールバックを解除して停止待機を通知する
        # @param entity rclpyが実行可否を確認する通信エンティティ
        # @else
        # @brief Release callback tracking and notify shutdown waiters.
        # @endif
        def ending_execution(self, entity):
            with self.condition:
                self.count -= 1
                self.condition.notify_all()

        ##
        # @if jp
        # @brief 新規受付を停止して処理中の呼び出しと所有ワーカーの終了を待つ
        # @else
        # @brief Stop admission and wait for active calls and workers.
        # @endif
        def stop(self):
            with self.condition:
                self.active = False
                self.condition.wait_for(lambda: self.count == 0)

    return Calls()


##
# @if jp
# @class FibonacciServerTraits
# @brief Fibonacciサーバーの型変換とRTC要求の対応を定義する
# @else
# @brief Define Fibonacci server conversions and RTC command mappings.
# @endif
class FibonacciServerTraits:
    ##
    # @if jp
    # @brief 対応するROS2生成アクション型を取得する
    # @return 対応するROS2生成アクション型。
    # @else
    # @brief Return the generated ROS2 action type.
    # @endif
    @staticmethod
    def action_type():
        from action_tutorials_interfaces.action import Fibonacci
        return Fibonacci

    ##
    # @brief valid_goal の型固有の変換または妥当性検証を行う。
    valid_goal = staticmethod(lambda value: 1 <= value.order <= 46)
    ##
    # @brief accept の型固有の変換または妥当性検証を行う。
    accept = staticmethod(lambda target, value: target.send_goal(value.order))
    ##
    # @brief feedback の型固有の変換または妥当性検証を行う。
    feedback = staticmethod(lambda action, values: action.Feedback(partial_sequence=values))
    ##
    # @brief result の型固有の変換または妥当性検証を行う。
    result = staticmethod(lambda action, values: action.Result(sequence=values))
    ##
    # @brief valid_values の型固有の変換または妥当性検証を行う。
    valid_values = staticmethod(lambda values: len(values) <= 47)


##
# @if jp
# @class ServerSession
# @brief アクションサーバーの要求・状態・結果応答を管理する
# @else
# @brief Manage ROS2 server goals, deferred results and shutdown.
# @endif
class ServerSession:
    ##
    # @if jp
    # @brief 状態と通信資源の所有情報を初期化する
    # @param endpoint 絶対ROS2アクション名
    # @param traits 型変換と値検証を定義するTraits
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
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

    ##
    # @if jp
    # @brief RTCの通知先または要求先を保持して通信受付を開始する
    # @param target 呼び出し先のRTCサービス参照
    # @return 通信受付を開始できた場合は真。
    # @else
    # @brief Retain the RTC target and start communication.
    # @endif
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

    ##
    # @if jp
    # @brief 保持しているゴールの状態一覧をROS2へ公開する
    # @else
    # @brief Publish the retained goal status list.
    # @endif
    def _status(self):
        from action_msgs.msg import GoalStatus, GoalStatusArray
        self.status_pub.publish(GoalStatusArray(status_list=[
            GoalStatus(goal_info=item.info, status=item.status)
            for item in self.entries.values()]))

    ##
    # @if jp
    # @brief 受信したゴールを検証してRTCへ受理判断を委譲する
    # @param request 受信したROS2サービス要求
    # @param response ROS2サービスの応答オブジェクト
    # @return 受理判断と受理時刻を設定したROS2応答。
    # @else
    # @brief Validate a goal and ask RTC whether to accept it.
    # @endif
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
                accepted = self.traits.accept(self.target, request.goal)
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

    ##
    # @if jp
    # @brief 対応ゴールの完了まで結果要求を保留して応答を返す
    # @param request 受信したROS2サービス要求
    # @param response ROS2サービスの応答オブジェクト
    # @return 対応するゴールの状態と結果を設定したROS2応答。
    # @else
    # @brief Defer a result request until its goal terminates.
    # @endif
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

    ##
    # @if jp
    # @brief UUIDと時刻に一致するゴールのキャンセル判断をRTCへ委譲する
    # @param request 受信したROS2サービス要求
    # @param response ROS2サービスの応答オブジェクト
    # @return キャンセルの応答コードと受け付けたゴール一覧。
    # @else
    # @brief Request or decide cancellation of the identified goal.
    # @endif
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
                    accepted = self.target.cancel()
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

    ##
    # @if jp
    # @brief RTCからの通知を検証してROS2へ途中経過または最終結果を送信する
    # @param key 共有状態またはゴールの識別キー
    # @param values 通知するFibonacci整数列
    # @param status ROS2ゴール状態（最終結果は4・5・6）
    # @else
    # @brief Validate RTC feedback or a terminal result and publish it to ROS2.
    # @endif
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

    ##
    # @brief 実行中のゴールを内部で選択してUUIDなしのRTC通知をROS2へ送る。
    # @param values 通知する整数列。
    # @param status 最終状態。途中経過ではNone。
    def notify_current(self, values, status=None):
        if (status is not None and status not in (4, 5, 6)) or not self.traits.valid_values(values):
            raise CORBA.BAD_PARAM()
        with self.lock:
            current = next((key for key, entry in self.entries.items() if entry.status < 4), None)
            if current is None:
                raise CORBA.BAD_INV_ORDER()
            self.notify(current, values, status)

    ##
    # @if jp
    # @brief 新規受付を停止して処理中の呼び出しと所有ワーカーの終了を待つ
    # @else
    # @brief Stop admission and wait for active calls and workers.
    # @endif
    def stop(self):
        with self.serial:
            with self.lock:
                self.active = False
                active = [(key, item) for key, item in self.entries.items() if item.status < 4]
            for key, item in active:
                try:
                    self.target.cancel()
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


##
# @if jp
# @brief 型とペア識別子と接続先に対応する共有状態の役割を取得する
# @param properties 接続先・ペア識別子などのアダプター設定
# @param role サーバー側の要求または通知の役割
# @param traits 型変換と値検証を定義するTraits
# @return 共有状態の識別キーと共有状態オブジェクト。
# @else
# @brief Claim one role in the shared session for this connection.
# @endif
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


##
# @if jp
# @brief 役割の所有権を返し、最後の利用者なら共有状態を解放する
# @param key 共有状態またはゴールの識別キー
# @param state 共有サーバー状態
# @param role サーバー側の要求または通知の役割
# @else
# @brief Release a session role and close the last owner.
# @endif
def _release(key, state, role):
    with _registry_lock:
        state.claims.remove(role)
        if not state.claims:
            state.stop()
            del _sessions[key]


##
# @if jp
# @class ServerProvider
# @brief RTC通知ConsumerへROS2送信用のServantを提供する
# @else
# @brief Provide a local notification servant for an RTC consumer.
# @endif
class ServerProvider(rtm.ServiceProviderBase):
    ##
    # @if jp
    # @brief 状態と通信資源の所有情報を初期化する
    # @param skeleton 生成IDLのServant基底クラス
    # @param traits 型変換と値検証を定義するTraits
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
    def __init__(self, skeleton, traits=FibonacciServerTraits):
        super().__init__()
        self.skeleton, self.state = skeleton, None
        self.traits = traits

    ##
    # @if jp
    # @brief 残存する通信資源を解放する
    # @else
    # @brief Release remaining resources.
    # @endif
    def __del__(self):
        self.shutdown()

    ##
    # @if jp
    # @brief 接続設定を検証し、共有状態と型付きCORBA参照を準備する
    # @param properties 接続先・ペア識別子などのアダプター設定
    # @return 初期化と参照の準備に成功した場合は真。
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
    def init(self, properties):
        self.shutdown()
        try:
            self.key, self.state = _claim(properties, 'notifications', self.traits)
            state = self.state

            ##
            # @if jp
            # @class Notifications
            # @brief 型付きのアクション通知を受け渡すServant
            # @else
            # @brief Implement the typed action notification interface.
            # @endif
            class Notifications(self.skeleton):
                ##
                # @if jp
                # @brief ゴールに対応する途中経過を通知する
                # @param values 通知するFibonacci整数列
                # @else
                # @brief Deliver feedback for the identified goal.
                # @endif
                def feedback(self, values):
                    state.notify_current(values)

                ##
                # @if jp
                # @brief ゴールの終了状態と計算結果を通知する
                # @param status ROS2ゴール状態（最終結果は4・5・6）
                # @param values 通知するFibonacci整数列
                # @else
                # @brief Deliver the terminal status and result for the identified goal.
                # @endif
                def result(self, status, values):
                    state.notify_current(values, status)

            self.activateServant(Notifications())
            return True
        except Exception:
            self.shutdown()
            return False

    ##
    # @if jp
    # @brief 通信を停止してCORBA参照と共有状態の所有権を解放する
    # @else
    # @brief Stop communication and release CORBA references and shared state.
    # @endif
    def shutdown(self):
        state, self.state = self.state, None
        if state is not None:
            state.stop()
        super().shutdown()
        if state is not None:
            _release(self.key, state, 'notifications')


##
# @if jp
# @class ServerConsumer
# @brief 外部ROS2のゴール要求をRTCの要求Providerへ渡す
# @else
# @brief Forward external goal decisions to an RTC command provider.
# @endif
class ServerConsumer(rtm.ServiceConsumerBase):
    ##
    # @if jp
    # @brief 状態と通信資源の所有情報を初期化する
    # @param interface 生成IDLの要求インターフェース型
    # @param traits 型変換と値検証を定義するTraits
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
    def __init__(self, interface, traits=FibonacciServerTraits):
        super().__init__(interface)
        self.traits = traits
        self.state = None

    ##
    # @if jp
    # @brief 残存する通信資源を解放する
    # @else
    # @brief Release remaining resources.
    # @endif
    def __del__(self):
        self.shutdown()

    ##
    # @if jp
    # @brief 接続設定を検証し、共有状態と型付きCORBA参照を準備する
    # @param target 呼び出し先のRTCサービス参照
    # @param properties 接続先・ペア識別子などのアダプター設定
    # @return 初期化と参照の準備に成功した場合は真。
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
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

    ##
    # @if jp
    # @brief 保持しているRTC参照に対する通信受付を開始する
    # @return 通信受付を開始できた場合は真。
    # @else
    # @brief Start receiving requests for the retained RTC target.
    # @endif
    def activate(self):
        return self.state is not None and self.state.start(self.target())

    ##
    # @if jp
    # @brief 通信受付と処理中の呼び出しを停止する
    # @else
    # @brief Stop admission and drain active requests.
    # @endif
    def deactivate(self):
        if self.state is not None:
            self.state.stop()

    ##
    # @if jp
    # @brief 通信を停止してCORBA参照と共有状態の所有権を解放する
    # @else
    # @brief Stop communication and release CORBA references and shared state.
    # @endif
    def shutdown(self):
        state = self.state
        super().shutdown()
        self.state = None
        if state is not None:
            _release(self.key, state, 'commands')


##
# @if jp
# @brief ROS2FibonacciActionServer の型付きアダプターをファクトリーへ登録する
# @param manager ファクトリーを使用するManager
# @else
# @brief Register Fibonacci action server adapters with the service factories.
# @endif
def ROS2FibonacciActionServerTransportInit(manager=None):
    import FibonacciAction_idl  # noqa: F401
    import ROS2ActionInterop
    import ROS2ActionInterop__POA
    rtm.ServiceProviderFactory.instance().addFactory(
        'ros2_action_server:ROS2ActionInterop::FibonacciNotifications',
        lambda: ServerProvider(ROS2ActionInterop__POA.FibonacciNotifications))
    rtm.ServiceConsumerFactory.instance().addFactory(
        'ros2_action_server:ROS2ActionInterop::FibonacciCommands',
        lambda: ServerConsumer(ROS2ActionInterop.FibonacciCommands))
