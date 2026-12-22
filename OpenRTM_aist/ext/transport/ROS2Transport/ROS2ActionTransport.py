##
# @file ROS2ActionTransport.py
# @brief ROS2アクションクライアントの型変換、共有状態とライフサイクル。
#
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


##
# @if jp
# @brief ROS2の非同期応答を期限付きで待ち、失敗をCORBA例外へ変換する
# @param future 待機または検証するROS2非同期処理
# @param timeout 応答待ちの上限秒数
# @return 完了した非同期処理の応答。
# @else
# @brief Wait for a future and check its response deadline.
# @endif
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


##
# @if jp
# @class FibonacciTraits
# @brief Fibonacciクライアントの型変換と値検証を定義する
# @else
# @brief Define Fibonacci client conversions and value validation.
# @endif
class FibonacciTraits:
    operation = 'send_goal'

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
    valid_goal = staticmethod(lambda value: 1 <= value <= 46)
    ##
    # @brief goal の型固有の変換または妥当性検証を行う。
    goal = staticmethod(lambda action, value: action.Goal(order=value))
    ##
    # @brief feedback の型固有の変換または妥当性検証を行う。
    feedback = staticmethod(lambda value: list(value.partial_sequence))
    ##
    # @brief result の型固有の変換または妥当性検証を行う。
    result = staticmethod(lambda value: list(value.sequence))
    ##
    # @brief valid_feedback, valid_result の型固有の変換または妥当性検証を行う。
    valid_feedback = valid_result = staticmethod(lambda value: len(value) <= 47)


##
# @if jp
# @class RotateAbsoluteTraits
# @brief RotateAbsoluteの型変換と有限値検証を定義する
# @else
# @brief Define RotateAbsolute conversions and finite goal validation.
# @endif
class RotateAbsoluteTraits:
    operation = 'rotate'

    ##
    # @if jp
    # @brief 対応するROS2生成アクション型を取得する
    # @return 対応するROS2生成アクション型。
    # @else
    # @brief Return the generated ROS2 action type.
    # @endif
    @staticmethod
    def action_type():
        from turtlesim.action import RotateAbsolute
        return RotateAbsolute

    ##
    # @if jp
    # @brief ゴールの値が型固有の許容範囲内か判定する
    # @param value 型固有の通知値または検証対象値
    # @return ゴールの値が許容範囲内の場合は真。
    # @else
    # @brief Validate the type-specific goal value.
    # @endif
    @staticmethod
    def valid_goal(value):
        import math
        return math.isfinite(value)

    ##
    # @brief goal の型固有の変換または妥当性検証を行う。
    goal = staticmethod(lambda action, value: action.Goal(theta=value))
    ##
    # @brief feedback の型固有の変換または妥当性検証を行う。
    feedback = staticmethod(lambda value: value.remaining)
    ##
    # @brief result の型固有の変換または妥当性検証を行う。
    result = staticmethod(lambda value: value.delta)
    ##
    # @brief valid_feedback, valid_result の型固有の変換または妥当性検証を行う。
    valid_feedback = valid_result = staticmethod(lambda value: True)


##
# @if jp
# @class _Pending
# @brief 送信ゴールのUUIDと受理・完了・有効状態を保持する
# @else
# @brief Retain the UUID and lifecycle state of a submitted goal.
# @endif
class _Pending:
    ##
    # @if jp
    # @brief 状態と通信資源の所有情報を初期化する
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
    def __init__(self):
        self.goal_id = uuid.uuid4().hex
        self.uuid_bytes = bytes.fromhex(self.goal_id)
        self.handle = None
        self.live = True
        self.done = False
        self.terminal = False


##
# @if jp
# @brief クライアントの受信処理を破棄前に待機できるコールバック群を生成する
# @return 受信処理の完了を追跡するコールバック群。
# @else
# @brief Create callback admission tracking for client shutdown.
# @endif
def _callback_group():
    from rclpy.callback_groups import CallbackGroup

    ##
    # @if jp
    # @class ActionCallbacks
    # @brief クライアント受信処理の受付と完了待ちを管理する
    # @else
    # @brief Serialize and drain action client reception callbacks.
    # @endif
    class ActionCallbacks(CallbackGroup):
        """Drain native action callbacks before destroying their waitable."""

        ##
        # @if jp
        # @brief 状態と通信資源の所有情報を初期化する
        # @else
        # @brief Initialize the instance state and resource ownership.
        # @endif
        def __init__(self):
            super().__init__()
            self.condition = threading.Condition()
            self.accepting = True
            self.running = False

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
                return self.accepting and not self.running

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
                if not self.accepting or self.running:
                    return False
                self.running = True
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
                self.running = False
                self.condition.notify_all()

        ##
        # @if jp
        # @brief 新規受付を停止して処理中の呼び出しと所有ワーカーの終了を待つ
        # @else
        # @brief Stop admission and wait for active calls and workers.
        # @endif
        def stop(self):
            with self.condition:
                self.accepting = False
                self.condition.wait_for(lambda: not self.running)

    return ActionCallbacks()


##
# @if jp
# @class _Session
# @brief アクションクライアントの要求・通知と停止処理を共有する
# @else
# @brief Share action client state, notification delivery and shutdown.
# @endif
class _Session:
    ##
    # @if jp
    # @brief 状態と通信資源の所有情報を初期化する
    # @param endpoint 絶対ROS2アクション名
    # @param traits 型変換と値検証を定義するTraits
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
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

    ##
    # @if jp
    # @brief RTCの通知先または要求先を保持して通信受付を開始する
    # @param target 呼び出し先のRTCサービス参照
    # @return 通信受付を開始できた場合は真。
    # @else
    # @brief Retain the RTC target and start communication.
    # @endif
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

    ##
    # @if jp
    # @brief キャンセルの応答を待たずにゴールの停止を要求する
    # @param handle ROS2の受理済みゴールハンドル
    # @else
    # @brief Request goal cancellation without waiting for its response.
    # @endif
    @staticmethod
    def _cancel_best_effort(handle):
        if handle is not None:
            try:
                handle.cancel_goal_async()
            except Exception:
                _log.debug('Action cancellation during cleanup failed', exc_info=True)

    ##
    # @if jp
    # @brief 新規受付を停止して処理中の呼び出しと所有ワーカーの終了を待つ
    # @else
    # @brief Stop admission and wait for active calls and workers.
    # @endif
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

    ##
    # @if jp
    # @brief 通知を停止し、ROS2クライアントと共有実行環境の利用権を解放する
    # @else
    # @brief Drain notifications and release owned ROS2 resources.
    # @endif
    def close(self):
        self.stop()
        try:
            self.callbacks.stop()
            self.client.destroy()
        finally:
            self.runtime.release()

    ##
    # @if jp
    # @brief 遅れて受理された無効なゴールをキャンセルする
    # @param pending 対象ゴールの要求状態
    # @param future 待機または検証するROS2非同期処理
    # @else
    # @brief Cancel a goal accepted after its request became invalid.
    # @endif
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

    ##
    # @if jp
    # @brief ゴール受理を待ち、結果とフィードバックの非同期受信を準備する
    # @param order Fibonacci列の要求次数（1～46）
    # @param timeout 応答待ちの上限秒数
    # @return 受理済みゴールの32桁16進UUID文字列。
    # @else
    # @brief Submit a goal and prepare its asynchronous response handling.
    # @endif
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

    ##
    # @if jp
    # @brief 指定されたゴールのキャンセルを要求または判断する
    # @param goal_id 対応するゴールのUUID文字列
    # @param timeout 応答待ちの上限秒数
    # @return 指定ゴールのキャンセルを受け付けた場合は真。
    # @else
    # @brief Request or decide cancellation of the identified goal.
    # @endif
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

    ##
    # @if jp
    # @brief 現在の有効なゴールに対応するRTC通知をキューへ登録する
    # @param pending 対象ゴールの要求状態
    # @param operation 呼び出す通知操作名
    # @param args 通知操作へ渡す引数
    # @else
    # @brief Queue a notification for the current live goal.
    # @endif
    def _enqueue(self, pending, operation, *args):
        with self.lock:
            if (not self.active or self.pending is not pending or not pending.live
                    or pending.done or pending.terminal):
                return
            if operation == 'result':
                pending.terminal = True
            self.queue.append((pending, operation, args))
            self.lock.notify()

    ##
    # @if jp
    # @brief UUIDと値を検証してROS2のフィードバックをRTC通知へ変換する
    # @param pending 対象ゴールの要求状態
    # @param message 受信したROS2メッセージ
    # @else
    # @brief Deliver feedback for the identified goal.
    # @endif
    def _feedback(self, pending, message):
        values = self.traits.feedback(message.feedback)
        if bytes(message.goal_id.uuid) != pending.uuid_bytes or not self.traits.valid_feedback(values):
            return
        self._enqueue(pending, 'feedback', values)

    ##
    # @if jp
    # @brief ROS2の完了応答を検証してRTCの結果通知へ変換する
    # @param pending 対象ゴールの要求状態
    # @param future 待機または検証するROS2非同期処理
    # @else
    # @brief Deliver the terminal status and result for the identified goal.
    # @endif
    def _result(self, pending, future):
        try:
            response = future.result()
            values = self.traits.result(response.result)
            if not self.traits.valid_result(values):
                raise CORBA.MARSHAL()
            self._enqueue(pending, 'result', response.status, values)
        except Exception:
            _log.exception('Action result reception failed')

    ##
    # @if jp
    # @brief 専用ワーカーでRTC通知を呼び、最終結果の配信状態を更新する
    # @else
    # @brief Invoke RTC notification operations on the dedicated worker.
    # @endif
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
                getattr(target, operation)(*args)
            except Exception:
                _log.exception('Action RTC notification failed')


##
# @if jp
# @brief 型とペア識別子と接続先に対応する共有状態の役割を取得する
# @param properties 接続先・ペア識別子などのアダプター設定
# @param kind クライアント側の要求または通知の役割
# @param traits 型変換と値検証を定義するTraits
# @return 共有状態の識別キーと共有状態オブジェクト。
# @else
# @brief Claim one role in the shared session for this connection.
# @endif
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


##
# @if jp
# @brief 役割の所有権を返し、最後の利用者なら共有状態を解放する
# @param key 共有状態またはゴールの識別キー
# @param session 共有クライアント状態
# @param kind クライアント側の要求または通知の役割
# @else
# @brief Release a session role and close the last owner.
# @endif
def _release(key, session, kind):
    with _sessions_lock:
        session.claims.remove(kind)
        if not session.claims:
            del _sessions[key]
            session.close()


##
# @if jp
# @class _Provider
# @brief RTC要求Consumerへ外部アクションを呼ぶServantを提供する
# @else
# @brief Provide a typed local servant to an RTC consumer.
# @endif
class _Provider(rtm.ServiceProviderBase):
    ##
    # @if jp
    # @brief 状態と通信資源の所有情報を初期化する
    # @param skeleton 生成IDLのServant基底クラス
    # @param traits 型変換と値検証を定義するTraits
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
    def __init__(self, skeleton, traits=None):
        super().__init__()
        self.skeleton = skeleton
        self.traits = traits
        self.session = None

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
            text = properties.getProperty('service.timeout_ms', '5000')
            if not text.isascii() or not text.isdigit() or not 1 <= int(text) <= 60000:
                return False
            timeout = int(text) / 1000.0
            self.key, self.session = _claim(properties, 'commands', self.traits)
            session = self.session

            ##
            # @if jp
            # @class Commands
            # @brief 型付きのRTC要求を共通アクション処理へ転送するServant
            # @else
            # @brief Forward typed RTC commands to the shared action client.
            # @endif
            class Commands(self.skeleton):
                ##
                # @if jp
                # @brief RTCのゴール要求を共通のアクション送信処理へ渡す
                # @param order Fibonacci列の要求次数（1～46）
                # @return 処理を開始できた場合は真。
                # @else
                # @brief Forward an RTC goal to the shared submission implementation.
                # @endif
                def send_goal(self, order):
                    try:
                        session.send(order, timeout)
                        return True
                    except CORBA.BAD_PARAM:
                        return False

                ##
                # @if jp
                # @brief 指定されたゴールのキャンセルを要求または判断する
                # @return 指定ゴールのキャンセルを受け付けた場合は真。
                # @else
                # @brief Request or decide cancellation of the identified goal.
                # @endif
                def cancel(self):
                    with session.lock:
                        current = session.pending
                        goal_id = current.goal_id if current is not None else ""
                    return session.cancel(goal_id, timeout)

            if self.traits is not None and self.traits.operation != 'send_goal':
                setattr(Commands, self.traits.operation, Commands.send_goal)
            self.activateServant(Commands())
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
        session, self.session = self.session, None
        try:
            if session is not None:
                session.stop()
            super().shutdown()
        finally:
            if session is not None:
                _release(self.key, session, 'commands')


##
# @if jp
# @class _Consumer
# @brief ROS2からのアクション通知をRTCの通知Providerへ渡す
# @else
# @brief Forward external action notifications to an RTC provider.
# @endif
class _Consumer(rtm.ServiceConsumerBase):
    ##
    # @if jp
    # @brief 状態と通信資源の所有情報を初期化する
    # @param interface 生成IDLの要求インターフェース型
    # @param traits 型変換と値検証を定義するTraits
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
    def __init__(self, interface, traits=None):
        super().__init__(interface)
        self.traits = traits
        self.session = None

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
            self.key, self.session = _claim(properties, 'notifications', self.traits)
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
        return self.session is not None and self.session.start(self.target())

    ##
    # @if jp
    # @brief 通信受付と処理中の呼び出しを停止する
    # @else
    # @brief Stop admission and drain active requests.
    # @endif
    def deactivate(self):
        if self.session is not None:
            self.session.stop()

    ##
    # @if jp
    # @brief 通信を停止してCORBA参照と共有状態の所有権を解放する
    # @else
    # @brief Stop communication and release CORBA references and shared state.
    # @endif
    def shutdown(self):
        session = self.session
        try:
            super().shutdown()
        finally:
            self.session = None
            if session is not None:
                _release(self.key, session, 'notifications')


##
# @if jp
# @brief ROS2FibonacciAction の型付きアダプターをファクトリーへ登録する
# @param manager ファクトリーを使用するManager
# @else
# @brief Register Fibonacci action client adapters with the service factories.
# @endif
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


##
# @if jp
# @brief ROS2RotateAbsoluteAction の型付きアダプターをファクトリーへ登録する
# @param manager ファクトリーを使用するManager
# @else
# @brief Register RotateAbsolute action adapters with the service factories.
# @endif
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
