##
# @file ROS2ServiceTransport.py
# @brief サービス相互運用のROS2 Service Transportを実装する。
#
"""ROS2 request/reply adapters using rclpy, separate from the data-port path."""

import threading
import time
import uuid

from omniORB import CORBA
import OpenRTM_aist as rtm


##
# @if jp
# @class _Runtime
# @brief rclpyノード、executorとContextの所有権を共有する実行環境。
# @else
# @brief Shared service node; only resources created here are shut down here.
# @endif
class _Runtime:
    """Shared service node; only resources created here are shut down here."""
    _lock = threading.RLock()
    _instance = None

    ##
    # @if jp
    # @brief 共有rclpy実行環境を取得して利用者数を増やす。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform acquire for this service adapter.
    # @endif
    @classmethod
    def acquire(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            cls._instance.users += 1
            return cls._instance

    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self):
        import rclpy
        from rclpy.context import Context
        from rclpy.executors import MultiThreadedExecutor
        from rclpy.callback_groups import ReentrantCallbackGroup

        self.rclpy = rclpy
        self.owned_context = not rclpy.ok()
        self.context = Context() if self.owned_context else rclpy.get_default_context()
        self.node = self.executor = self.thread = None
        self.users = 0
        self.stopping = threading.Event()
        try:
            if self.owned_context:
                rclpy.init(args=[], context=self.context)
            self.node = rclpy.create_node('openrtm_services_' + uuid.uuid4().hex,
                                         context=self.context)
            self.group = ReentrantCallbackGroup()
            self.executor = MultiThreadedExecutor(num_threads=4, context=self.context)
            self.executor.add_node(self.node)
            self.thread = threading.Thread(target=self._spin, name='OpenRTM-ROS2-services', daemon=True)
            self.thread.start()
        except Exception:
            self._close()
            raise

    ##
    # @if jp
    # @brief 共有executorを駆動し要求ごとの例外を捕捉して受信を継続する。
    # @else
    # @brief Perform spin for this service adapter.
    # @endif
    def _spin(self):
        while not self.stopping.is_set() and self.context.ok():
            try:
                self.executor.spin_once(timeout_sec=0.1)
            except Exception as exc:
                # A failed RTC request must not stop reception of other requests.
                if not self.stopping.is_set():
                    self.node.get_logger().error('ROS2 service request failed: ' + str(exc))

    ##
    # @if jp
    # @brief 所有するexecutorとノードを停止し所有しているContextのみ終了する。
    # @else
    # @brief Perform close for this service adapter.
    # @endif
    def _close(self):
        self.stopping.set()
        if self.executor is not None:
            try:
                self.executor.shutdown()
            except Exception:
                pass
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join()
        if self.node is not None:
            try:
                self.node.destroy_node()
            except Exception:
                pass
        if self.owned_context and self.context.ok():
            try:
                self.context.shutdown()
            except Exception:
                pass

    ##
    # @if jp
    # @brief 共有資源の利用者を減らし最後の利用者なら終了処理を行う。
    # @else
    # @brief Perform release for this service adapter.
    # @endif
    def release(self):
        with type(self)._lock:
            self.users -= 1
            if self.users != 0:
                return
            type(self)._instance = None
        self._close()


##
# @if jp
# @class _Calls
# @brief 新規受付の可否と処理中要求の終了待ちを管理する状態。
# @else
# @brief Provide the Calls implementation.
# @endif
class _Calls:
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self):
        self.condition = threading.Condition()
        self.accepting = True
        self.count = 0

    ##
    # @if jp
    # @brief 新規受付が有効なら処理中要求数を増やす。
    # @else
    # @brief Perform enter for this service adapter.
    # @endif
    def enter(self):
        with self.condition:
            if not self.accepting:
                raise CORBA.COMM_FAILURE()
            self.count += 1

    ##
    # @if jp
    # @brief 処理中要求数を減らして停止待機を通知する。
    # @else
    # @brief Perform leave for this service adapter.
    # @endif
    def leave(self):
        with self.condition:
            self.count -= 1
            self.condition.notify_all()

    ##
    # @if jp
    # @brief 新規受付や動作を停止し処理中操作の終了を待つ。
    # @else
    # @brief Perform stop for this service adapter.
    # @endif
    def stop(self):
        with self.condition:
            self.accepting = False
            self.condition.wait_for(lambda: self.count == 0)


##
# @if jp
# @class _Client
# @brief 型付きROS2サービスの探索と期限付きの呼び出しを行うクライアント。
# @else
# @brief Provide the Client implementation.
# @endif
class _Client:
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param runtime 共有するrclpy実行環境。
    # @param service_type ROS2生成サービス型。
    # @param endpoint 外部ミドルウェアの接続先。
    # @param timeout 応答待ちの上限秒数。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, runtime, service_type, endpoint, timeout):
        self.runtime = runtime
        self.timeout = timeout
        self.calls = _Calls()
        self.client = runtime.node.create_client(service_type, endpoint, callback_group=runtime.group)

    ##
    # @if jp
    # @brief 外部サービスへ要求を送り指定期限内の応答を取得する。
    # @param request ROS2サービスの要求オブジェクト。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform call for this service adapter.
    # @endif
    def call(self, request):
        self.calls.enter()
        try:
            deadline = time.monotonic() + self.timeout
            if not self.client.wait_for_service(timeout_sec=self.timeout):
                raise CORBA.TRANSIENT()
            future = self.client.call_async(request)
            done = threading.Event()
            future.add_done_callback(lambda _: done.set())
            if not done.wait(max(0.0, deadline - time.monotonic())):
                future.cancel()
                self.client.remove_pending_request(future)
                raise CORBA.TIMEOUT()
            try:
                response = future.result()
            except Exception as exc:
                raise CORBA.TRANSIENT() from exc
            if response is None:
                raise CORBA.TRANSIENT()
            return response
        finally:
            self.calls.leave()

    ##
    # @if jp
    # @brief 新規操作を停止して所有する接続と資源を解放する。
    # @else
    # @brief Perform close for this service adapter.
    # @endif
    def close(self):
        self.calls.stop()
        self.runtime.node.destroy_client(self.client)


##
# @if jp
# @class _Provider
# @brief 型付きのローカルServantと外部クライアントを所有するProvider。
# @else
# @brief Provide the Provider implementation.
# @endif
class _Provider(rtm.ServiceProviderBase):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param traits サービス型と変換関数を保持する型情報。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, traits):
        super().__init__()
        self.traits = traits
        self.runtime = self.client = None

    ##
    # @if jp
    # @brief 所有している通信資源と参照を解放する。
    # @else
    # @brief Perform del for this service adapter.
    # @endif
    def __del__(self):
        self.shutdown()

    ##
    # @if jp
    # @brief 接続設定とRTC参照を検証してアダプターを初期化する。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @return 初期化と型検証に成功した場合は真。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def init(self, properties):
        self.shutdown()
        try:
            timeout = int(properties.getProperty('service.timeout_ms', '5000'))
            endpoint = properties.getProperty('service.endpoint')
            if not endpoint or not 1 <= timeout <= 60000:
                return False
            self.runtime = _Runtime.acquire()
            self.client = _Client(self.runtime, self.traits.service_type, endpoint, timeout / 1000.0)
            self.activateServant(self.traits.servant(self.client))
            return True
        except Exception:
            self.shutdown()
            return False

    ##
    # @if jp
    # @brief 新規受付と処理中呼び出しを停止し通信資源と参照を解放する。
    # @else
    # @brief Perform shutdown for this service adapter.
    # @endif
    def shutdown(self):
        client, self.client = self.client, None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        super().shutdown()
        runtime, self.runtime = self.runtime, None
        if runtime is not None:
            try:
                runtime.release()
            except Exception:
                pass


##
# @if jp
# @class _Consumer
# @brief 外部ROS2サービス要求を既存RTC Providerへ転送するアダプター。
# @else
# @brief Provide the Consumer implementation.
# @endif
class _Consumer(rtm.ServiceConsumerBase):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param traits サービス型と変換関数を保持する型情報。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, traits):
        super().__init__(traits.interface)
        self.traits = traits
        self.runtime = self.service = self.calls = None
        self.endpoint = ''

    ##
    # @if jp
    # @brief 所有している通信資源と参照を解放する。
    # @else
    # @brief Perform del for this service adapter.
    # @endif
    def __del__(self):
        self.shutdown()

    ##
    # @if jp
    # @brief 接続設定とRTC参照を検証してアダプターを初期化する。
    # @param target 呼び出し先のRTCサービス参照。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @return 初期化と型検証に成功した場合は真。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def init(self, target, properties):
        self.shutdown()
        self.endpoint = properties.getProperty('service.endpoint')
        return bool(self.endpoint) and self.bindTarget(target)

    ##
    # @if jp
    # @brief 保持しているRTC参照への外部要求受付を開始する。
    # @return 受付を開始できる場合は真。
    # @else
    # @brief Perform activate for this service adapter.
    # @endif
    def activate(self):
        if self.service is not None:
            return True
        if CORBA.is_nil(self.target()):
            return False
        try:
            self.runtime = _Runtime.acquire()
            calls = self.calls = _Calls()
            target = self.target()
            # Pending callbacks retain their activation's admission gate. They
            # must not enter a newly activated server after a stop/restart.
            ##
            # @if jp
            # @brief ROS2要求と応答を対応するRTCサービス操作へ変換する。
            # @param request ROS2サービスの要求オブジェクト。
            # @param response ROS2サービスの応答オブジェクト。
            # @return 呼び出し先の操作結果または検証用の生成物。
            # @else
            # @brief Perform invoke for this service adapter.
            # @endif
            def invoke(request, response):
                return self._invoke(request, response, calls, target)
            self.service = self.runtime.node.create_service(
                self.traits.service_type, self.endpoint, invoke,
                callback_group=self.runtime.group)
            return True
        except Exception:
            self.deactivate()
            return False

    ##
    # @if jp
    # @brief 活性化時の受付状態を確認してROS2要求をRTCへ転送する。
    # @param request ROS2サービスの要求オブジェクト。
    # @param response ROS2サービスの応答オブジェクト。
    # @param calls 活性化時の新規受付と処理中要求の状態。
    # @param target 呼び出し先のRTCサービス参照。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform invoke for this service adapter.
    # @endif
    def _invoke(self, request, response, calls, target):
        calls.enter()
        try:
            return self.traits.invoke(target, request, response)
        finally:
            calls.leave()

    ##
    # @if jp
    # @brief 外部要求の受付を停止して処理中の呼び出しを待つ。
    # @else
    # @brief Perform deactivate for this service adapter.
    # @endif
    def deactivate(self):
        if self.calls is not None:
            self.calls.stop()
        service, self.service = self.service, None
        runtime, self.runtime = self.runtime, None
        if service is not None:
            try:
                runtime.node.destroy_service(service)
            except Exception:
                pass
        if runtime is not None:
            try:
                runtime.release()
            except Exception:
                pass


##
# @if jp
# @brief サービス型の変換処理を組み合わせて両側のファクトリーを登録する。
# @param type_name 登録済みのサービス型名。
# @param service_type ROS2生成サービス型。
# @param interface RTC側の生成IDLインターフェース型。
# @param skeleton 生成IDLのServant基底クラス。
# @param operation 実行する操作または操作名。
# @param to_request RTC引数からROS2要求へ変換する関数。
# @param from_response ROS2応答からIDL値へ変換する関数。
# @param invoke 既存RTCへ要求を転送する関数。
# @else
# @brief Perform register for this service adapter.
# @endif
def _register(type_name, service_type, interface, skeleton, operation, to_request, from_response, invoke):
    ##
    # @if jp
    # @class Servant
    # @brief 型固有の変換関数を使いRTC要求をROS2クライアントへ渡すServant。
    # @else
    # @brief Provide the Servant implementation.
    # @endif
    class Servant(skeleton):
        ##
        # @if jp
        # @brief 状態、同期機構と通信資源の所有情報を初期化する。
        # @param client 外部サービスを呼ぶクライアント。
        # @else
        # @brief Perform init for this service adapter.
        # @endif
        def __init__(self, client):
            self.client = client

    ##
    # @if jp
    # @brief 外部サービスへ要求を送り指定期限内の応答を取得する。
    # @param args 呼び出し先または例外フックへ渡す引数。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform call for this service adapter.
    # @endif
    def call(self, *args):
        return from_response(self.client.call(to_request(*args)))

    setattr(Servant, operation, call)

    ##
    # @if jp
    # @class Traits
    # @brief ROS2サービス型、IDL型と各方向の変換関数を保持する型情報。
    # @else
    # @brief Provide the Traits implementation.
    # @endif
    class Traits:
        pass

    traits = Traits()
    traits.service_type, traits.interface, traits.servant, traits.invoke = service_type, interface, Servant, invoke
    key = 'ros2:ROS2Interop::' + type_name
    rtm.ServiceProviderFactory.instance().addFactory(key, lambda: _Provider(traits))
    rtm.ServiceConsumerFactory.instance().addFactory(key, lambda: _Consumer(traits))


##
# @if jp
# @brief ROS2 Add Two Ints Service Transport のアダプターをファクトリーへ登録する。
# @param manager ファクトリーを使用するManager。
# @else
# @brief Register the service adapter factories for ROS2 Add Two Ints Service Transport Init.
# @endif
def ROS2AddTwoIntsServiceTransportInit(manager=None):
    import AddTwoInts_idl  # noqa: F401: register the example's IDL definitions
    import ROS2Interop
    import ROS2Interop__POA
    from example_interfaces.srv import AddTwoInts

    ##
    # @if jp
    # @brief ROS2要求と応答を対応するRTCサービス操作へ変換する。
    # @param target 呼び出し先のRTCサービス参照。
    # @param request ROS2サービスの要求オブジェクト。
    # @param response ROS2サービスの応答オブジェクト。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform invoke for this service adapter.
    # @endif
    def invoke(target, request, response):
        response.sum = target.add(request.a, request.b)
        return response

    _register('AddTwoIntsService', AddTwoInts, ROS2Interop.AddTwoIntsService,
              ROS2Interop__POA.AddTwoIntsService, 'add',
              lambda a, b: AddTwoInts.Request(a=a, b=b), lambda response: response.sum, invoke)


##
# @if jp
# @brief ROS2 Standard Service Transport のアダプターをファクトリーへ登録する。
# @param manager ファクトリーを使用するManager。
# @else
# @brief Register the service adapter factories for ROS2 Standard Service Transport Init.
# @endif
def ROS2StandardServiceTransportInit(manager=None):
    import StandardServices_idl  # noqa: F401
    import ROS2Interop
    import ROS2Interop__POA
    from std_srvs.srv import SetBool, Trigger

    ##
    # @if jp
    # @brief ROS2のsuccessとmessageをIDLの応答構造体へ変換する。
    # @param response ROS2サービスの応答オブジェクト。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform result for this service adapter.
    # @endif
    def result(response):
        return ROS2Interop.StatusResponse(response.success, response.message)

    ##
    # @if jp
    # @brief 真偽値の設定要求をRTCへ渡して応答をROS2へ変換する。
    # @param target 呼び出し先のRTCサービス参照。
    # @param request ROS2サービスの要求オブジェクト。
    # @param response ROS2サービスの応答オブジェクト。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform set bool for this service adapter.
    # @endif
    def set_bool(target, request, response):
        value = target.set(request.data)
        response.success, response.message = value.success, value.message
        return response

    ##
    # @if jp
    # @brief 引数なしの実行要求をRTCへ渡して応答をROS2へ変換する。
    # @param target 呼び出し先のRTCサービス参照。
    # @param request ROS2サービスの要求オブジェクト。
    # @param response ROS2サービスの応答オブジェクト。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform trigger for this service adapter.
    # @endif
    def trigger(target, request, response):
        value = target.trigger()
        response.success, response.message = value.success, value.message
        return response

    _register('SetBoolService', SetBool, ROS2Interop.SetBoolService,
              ROS2Interop__POA.SetBoolService, 'set',
              lambda data: SetBool.Request(data=data), result, set_bool)
    _register('TriggerService', Trigger, ROS2Interop.TriggerService,
              ROS2Interop__POA.TriggerService, 'trigger', Trigger.Request, result, trigger)


##
# @if jp
# @brief ROS2 Service Transport のアダプターをファクトリーへ登録する。
# @param manager ファクトリーを使用するManager。
# @else
# @brief Register the service adapter factories for ROS2 Service Transport Init.
# @endif
def ROS2ServiceTransportInit(manager=None):
    ROS2AddTwoIntsServiceTransportInit(manager)
    ROS2StandardServiceTransportInit(manager)
