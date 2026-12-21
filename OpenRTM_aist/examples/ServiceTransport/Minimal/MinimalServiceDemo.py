##
# @file MinimalServiceDemo.py
# @brief サービス相互運用のMinimal Service Demoを実装する。
#
"""Generate MinimalEcho.idl, then run this file to exercise both factories."""

import threading
import Minimal
import Minimal__POA
import OpenRTM_aist as rtm
import RTC
from MinimalServiceTransport import MinimalServiceTransportInit


##
# @if jp
# @brief サンプルの接続と呼び出しを実行して終了時に資源を解放する。
# @else
# @brief Perform main for this service adapter.
# @endif
def main():
    manager = rtm.Manager.init(['minimal-demo', '-o', 'naming.enable:NO',
                                '-o', 'logger.enable:NO', '-o', 'manager.shutdown_auto:NO'])
    manager.activateManager()
    manager.getPOA()._get_the_POAManager().activate()
    MinimalServiceTransportInit(manager)
    consumer_port, provider_port = rtm.CorbaPort('local_client'), rtm.CorbaPort('periodic_server')
    received = threading.Event()

    ##
    # @if jp
    # @class Echo
    # @brief 文字列の要求と応答を実装するサンプルまたは検証用Servant。
    # @else
    # @brief Provide the Echo implementation.
    # @endif
    class Echo(Minimal__POA.EchoService):
        ##
        # @if jp
        # @brief 受信文字列をサンプル実装または外部のEcho受付へ渡し応答を返す。
        # @param value 呼び出し対象へ渡す要求値。
        # @return 呼び出し先の操作結果または検証用の生成物。
        # @else
        # @brief Perform echo for this service adapter.
        # @endif
        def echo(self, value):
            received.set()
            return 'rtc: ' + value

    client = rtm.CorbaConsumer(Minimal.EchoService)
    consumer_port.registerConsumer('echo', 'Minimal::EchoService', client)
    provider_port.registerProvider('echo', 'Minimal::EchoService', Echo())
    consumer_port.setConsumerInterface('echo', 'Minimal::EchoService', 'minimal')
    provider_port.setProviderInterface('echo', 'Minimal::EchoService', 'minimal')
    try:
        provider_port.activateInterfaces()
        for port in (consumer_port, provider_port):
            code, _ = port.connect(RTC.ConnectorProfile('minimal', '', [], []))
            if code != RTC.RTC_OK:
                raise RuntimeError('Service connection failed: ' + str(code))
        print('Local Provider returned: ' + client._ptr().echo('OpenRTM'))
        if not received.wait(2):
            raise RuntimeError('Periodic consumer did not invoke the RTC service')
    finally:
        consumer_port.disconnect_all()
        provider_port.disconnect_all()
        provider_port.deactivateInterfaces()
        manager.shutdown()


if __name__ == '__main__':
    main()
