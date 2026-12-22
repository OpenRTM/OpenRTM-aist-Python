##
# @file SimpleServiceDemo.py
# @brief サービス相互運用のSimple Service Demoを実装する。
#
"""Run after ``omniidl -bpython ServiceInterop.idl`` in this directory."""

import sys
import Interop
import Interop__POA
import OpenRTM_aist as rtm
import RTC
from LoopbackServiceTransport import LoopbackServiceTransportInit


##
# @if jp
# @class Echo
# @brief 文字列の要求と応答を実装するサンプルまたは検証用Servant。
# @else
# @brief Provide the Echo implementation.
# @endif
class Echo(Interop__POA.EchoService):
    ##
    # @if jp
    # @brief 受信文字列をサンプル実装または外部のEcho受付へ渡し応答を返す。
    # @param value 呼び出し対象へ渡す要求値。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform echo for this service adapter.
    # @endif
    def echo(self, value):
        return 'echo:' + value


##
# @if jp
# @brief サンプルの接続と呼び出しを実行して終了時に資源を解放する。
# @else
# @brief Perform main for this service adapter.
# @endif
def main():
    manager = rtm.Manager.init([sys.argv[0], '-o', 'naming.enable:NO',
                                '-o', 'logger.enable:NO', '-o', 'manager.shutdown_auto:NO',
                                *sys.argv[1:]])
    manager.activateManager()
    manager.getPOA()._get_the_POAManager().activate()
    LoopbackServiceTransportInit(manager)
    server, client = rtm.CorbaPort('server'), rtm.CorbaPort('client')
    consumer = rtm.CorbaConsumer(Interop.EchoService)
    server.registerProvider('echo', 'Interop::EchoService', Echo())
    client.registerConsumer('echo', 'Interop::EchoService', consumer)
    options = rtm.Properties()
    options.setProperty('service.endpoint', 'local_echo')
    server.setProviderInterface('echo', 'Interop::EchoService', 'loopback', options)
    client.setConsumerInterface('echo', 'Interop::EchoService', 'loopback', options)
    try:
        server.activateInterfaces()
        for port in (server, client):
            code, _ = port.connect(RTC.ConnectorProfile('loopback', '', [], []))
            if code != RTC.RTC_OK:
                raise RuntimeError('Service connection failed: ' + str(code))
        print(consumer._ptr().echo('hello'))
    finally:
        client.disconnect_all()
        server.disconnect_all()
        server.deactivateInterfaces()
        manager.shutdown()


if __name__ == '__main__':
    main()
