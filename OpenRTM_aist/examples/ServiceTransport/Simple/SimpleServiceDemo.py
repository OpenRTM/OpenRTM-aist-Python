"""Run after ``omniidl -bpython ServiceInterop.idl`` in this directory."""

import sys
import Interop
import Interop__POA
import OpenRTM_aist as rtm
import RTC
from LoopbackServiceTransport import LoopbackServiceTransportInit


class Echo(Interop__POA.EchoService):
    def echo(self, value):
        return 'echo:' + value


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
