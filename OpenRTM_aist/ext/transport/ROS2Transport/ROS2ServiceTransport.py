"""ROS2 request/reply adapters using rclpy, separate from the data-port path."""

import threading
import time
import uuid

from omniORB import CORBA
import OpenRTM_aist as rtm


class _Runtime:
    """Shared service node; only resources created here are shut down here."""
    _lock = threading.RLock()
    _instance = None

    @classmethod
    def acquire(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            cls._instance.users += 1
            return cls._instance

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

    def _spin(self):
        while not self.stopping.is_set() and self.context.ok():
            try:
                self.executor.spin_once(timeout_sec=0.1)
            except Exception as exc:
                # A failed RTC request must not stop reception of other requests.
                if not self.stopping.is_set():
                    self.node.get_logger().error('ROS2 service request failed: ' + str(exc))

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

    def release(self):
        with type(self)._lock:
            self.users -= 1
            if self.users != 0:
                return
            type(self)._instance = None
        self._close()


class _Calls:
    def __init__(self):
        self.condition = threading.Condition()
        self.accepting = True
        self.count = 0

    def enter(self):
        with self.condition:
            if not self.accepting:
                raise CORBA.COMM_FAILURE()
            self.count += 1

    def leave(self):
        with self.condition:
            self.count -= 1
            self.condition.notify_all()

    def stop(self):
        with self.condition:
            self.accepting = False
            self.condition.wait_for(lambda: self.count == 0)


class _Client:
    def __init__(self, runtime, service_type, endpoint, timeout):
        self.runtime = runtime
        self.timeout = timeout
        self.calls = _Calls()
        self.client = runtime.node.create_client(service_type, endpoint, callback_group=runtime.group)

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

    def close(self):
        self.calls.stop()
        self.runtime.node.destroy_client(self.client)


class _Provider(rtm.ServiceProviderBase):
    def __init__(self, traits):
        super().__init__()
        self.traits = traits
        self.runtime = self.client = None

    def __del__(self):
        self.shutdown()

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


class _Consumer(rtm.ServiceConsumerBase):
    def __init__(self, traits):
        super().__init__(traits.interface)
        self.traits = traits
        self.runtime = self.service = self.calls = None
        self.endpoint = ''

    def __del__(self):
        self.shutdown()

    def init(self, target, properties):
        self.shutdown()
        self.endpoint = properties.getProperty('service.endpoint')
        return bool(self.endpoint) and self.bindTarget(target)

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
            def invoke(request, response):
                return self._invoke(request, response, calls, target)
            self.service = self.runtime.node.create_service(
                self.traits.service_type, self.endpoint, invoke,
                callback_group=self.runtime.group)
            return True
        except Exception:
            self.deactivate()
            return False

    def _invoke(self, request, response, calls, target):
        calls.enter()
        try:
            return self.traits.invoke(target, request, response)
        finally:
            calls.leave()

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


def _register(type_name, service_type, interface, skeleton, operation, to_request, from_response, invoke):
    class Servant(skeleton):
        def __init__(self, client):
            self.client = client

    def call(self, *args):
        return from_response(self.client.call(to_request(*args)))

    setattr(Servant, operation, call)

    class Traits:
        pass

    traits = Traits()
    traits.service_type, traits.interface, traits.servant, traits.invoke = service_type, interface, Servant, invoke
    key = 'ros2:ROS2Interop::' + type_name
    rtm.ServiceProviderFactory.instance().addFactory(key, lambda: _Provider(traits))
    rtm.ServiceConsumerFactory.instance().addFactory(key, lambda: _Consumer(traits))


def ROS2AddTwoIntsServiceTransportInit(manager=None):
    import AddTwoInts_idl  # noqa: F401: register the example's IDL definitions
    import ROS2Interop
    import ROS2Interop__POA
    from example_interfaces.srv import AddTwoInts

    def invoke(target, request, response):
        response.sum = target.add(request.a, request.b)
        return response

    _register('AddTwoIntsService', AddTwoInts, ROS2Interop.AddTwoIntsService,
              ROS2Interop__POA.AddTwoIntsService, 'add',
              lambda a, b: AddTwoInts.Request(a=a, b=b), lambda response: response.sum, invoke)


def ROS2StandardServiceTransportInit(manager=None):
    import StandardServices_idl  # noqa: F401
    import ROS2Interop
    import ROS2Interop__POA
    from std_srvs.srv import SetBool, Trigger

    def result(response):
        return ROS2Interop.StatusResponse(response.success, response.message)

    def set_bool(target, request, response):
        value = target.set(request.data)
        response.success, response.message = value.success, value.message
        return response

    def trigger(target, request, response):
        value = target.trigger()
        response.success, response.message = value.success, value.message
        return response

    _register('SetBoolService', SetBool, ROS2Interop.SetBoolService,
              ROS2Interop__POA.SetBoolService, 'set',
              lambda data: SetBool.Request(data=data), result, set_bool)
    _register('TriggerService', Trigger, ROS2Interop.TriggerService,
              ROS2Interop__POA.TriggerService, 'trigger', Trigger.Request, result, trigger)


def ROS2ServiceTransportInit(manager=None):
    ROS2AddTwoIntsServiceTransportInit(manager)
    ROS2StandardServiceTransportInit(manager)
