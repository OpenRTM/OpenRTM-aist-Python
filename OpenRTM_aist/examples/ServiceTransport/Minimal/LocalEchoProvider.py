import Minimal__POA
import OpenRTM_aist as rtm


class Echo(Minimal__POA.EchoService):
    def echo(self, value):
        return 'local: ' + value


class Provider(rtm.ServiceProviderBase):
    def init(self, properties):
        self.shutdown()
        self.activateServant(Echo())
        return True


def RegisterLocalEchoProvider():
    rtm.ServiceProviderFactory.instance().addFactory('minimal:Minimal::EchoService', Provider)
