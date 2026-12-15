"""In-process request/reply adapter, corresponding to C++ PR #1256."""

from omniORB import CORBA
import Interop
import Interop__POA
import OpenRTM_aist as rtm
from OpenRTM_aist.examples.ServiceTransport._LoopbackSupport import (
    _Endpoint, _registry, _registry_lock, request)


class _ClientServant(Interop__POA.EchoService):
    def __init__(self, endpoint: str):
        self.endpoint = endpoint

    def echo(self, value):
        return request(self.endpoint, value)


class LoopbackProvider(rtm.ServiceProviderBase):
    def init(self, properties):
        self.shutdown()
        endpoint = properties.getProperty('service.endpoint')
        if not endpoint:
            return False
        self.activateServant(_ClientServant(endpoint))
        return True


class LoopbackConsumer(rtm.ServiceConsumerBase):
    def __init__(self):
        super().__init__(Interop.EchoService)
        self._endpoint = None
        self._name = ''

    def __del__(self):
        self.shutdown()

    def init(self, target, properties):
        self.shutdown()
        self._name = properties.getProperty('service.endpoint')
        return bool(self._name) and self.bindTarget(target)

    def activate(self):
        if self._endpoint is not None:
            return True
        if CORBA.is_nil(self.target()):
            return False
        endpoint = _Endpoint(self.target().echo)
        with _registry_lock:
            if self._name in _registry:
                return False
            _registry[self._name] = endpoint
        self._endpoint = endpoint
        return True

    def deactivate(self):
        endpoint, self._endpoint = self._endpoint, None
        if endpoint is None:
            return
        with _registry_lock:
            if _registry.get(self._name) is endpoint:
                del _registry[self._name]
        endpoint.close()


def LoopbackServiceTransportInit(manager=None):
    for name in ('loopback', 'loopback_alt'):
        key = name + ':Interop::EchoService'
        rtm.ServiceProviderFactory.instance().addFactory(key, LoopbackProvider)
        rtm.ServiceConsumerFactory.instance().addFactory(key, LoopbackConsumer)
