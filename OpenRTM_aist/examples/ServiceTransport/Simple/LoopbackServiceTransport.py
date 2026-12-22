##
# @file LoopbackServiceTransport.py
# @brief サービス相互運用のLoopback Service Transportを実装する。
#
"""In-process request/reply adapter, corresponding to C++ PR #1256."""

from omniORB import CORBA
import Interop
import Interop__POA
import OpenRTM_aist as rtm
from OpenRTM_aist.examples.ServiceTransport._LoopbackSupport import (
    _Endpoint, _registry, _registry_lock, request)


##
# @if jp
# @class _ClientServant
# @brief RTCのEcho要求をLoopbackの受付へ渡すServant。
# @else
# @brief Provide the Client Servant implementation.
# @endif
class _ClientServant(Interop__POA.EchoService):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param endpoint 外部ミドルウェアの接続先。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, endpoint: str):
        self.endpoint = endpoint

    ##
    # @if jp
    # @brief 受信文字列をサンプル実装または外部のEcho受付へ渡し応答を返す。
    # @param value 呼び出し対象へ渡す要求値。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform echo for this service adapter.
    # @endif
    def echo(self, value):
        return request(self.endpoint, value)


##
# @if jp
# @class LoopbackProvider
# @brief Loopback要求を送るローカルEcho Servantを提供するアダプター。
# @else
# @brief Provide the Loopback Provider implementation.
# @endif
class LoopbackProvider(rtm.ServiceProviderBase):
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
        endpoint = properties.getProperty('service.endpoint')
        if not endpoint:
            return False
        self.activateServant(_ClientServant(endpoint))
        return True


##
# @if jp
# @class LoopbackConsumer
# @brief Loopback受付から既存RTCのEcho Providerへ要求を転送するアダプター。
# @else
# @brief Provide the Loopback Consumer implementation.
# @endif
class LoopbackConsumer(rtm.ServiceConsumerBase):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self):
        super().__init__(Interop.EchoService)
        self._endpoint = None
        self._name = ''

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
        self._name = properties.getProperty('service.endpoint')
        return bool(self._name) and self.bindTarget(target)

    ##
    # @if jp
    # @brief 保持しているRTC参照への外部要求受付を開始する。
    # @return 受付を開始できる場合は真。
    # @else
    # @brief Perform activate for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 外部要求の受付を停止して処理中の呼び出しを待つ。
    # @else
    # @brief Perform deactivate for this service adapter.
    # @endif
    def deactivate(self):
        endpoint, self._endpoint = self._endpoint, None
        if endpoint is None:
            return
        with _registry_lock:
            if _registry.get(self._name) is endpoint:
                del _registry[self._name]
        endpoint.close()


##
# @if jp
# @brief Loopback Service Transport のアダプターをファクトリーへ登録する。
# @param manager ファクトリーを使用するManager。
# @else
# @brief Register the service adapter factories for Loopback Service Transport Init.
# @endif
def LoopbackServiceTransportInit(manager=None):
    for name in ('loopback', 'loopback_alt'):
        key = name + ':Interop::EchoService'
        rtm.ServiceProviderFactory.instance().addFactory(key, LoopbackProvider)
        rtm.ServiceConsumerFactory.instance().addFactory(key, LoopbackConsumer)
