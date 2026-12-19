"""Generate MinimalEcho.idl, then run this file to exercise both factories."""

import threading
import Minimal
import Minimal__POA
import OpenRTM_aist as rtm
import RTC
from MinimalServiceTransport import MinimalServiceTransportInit


def main():
    manager = rtm.Manager.init(['minimal-demo', '-o', 'naming.enable:NO',
                                '-o', 'logger.enable:NO', '-o', 'manager.shutdown_auto:NO'])
    manager.activateManager()
    manager.getPOA()._get_the_POAManager().activate()
    MinimalServiceTransportInit(manager)
    consumer_port, provider_port = rtm.CorbaPort('local_client'), rtm.CorbaPort('periodic_server')
    received = threading.Event()

    class Echo(Minimal__POA.EchoService):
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
