import threading
from omniORB import CORBA
import Minimal
import OpenRTM_aist as rtm


class Consumer(rtm.ServiceConsumerBase):
    def __init__(self):
        super().__init__(Minimal.EchoService)
        self._interval = 0.5
        self._stop = threading.Event()
        self._worker = None

    def __del__(self):
        self.shutdown()

    def init(self, target, properties):
        self.shutdown()
        try:
            interval = int(properties.getProperty('service.interval_ms', '500'))
        except ValueError:
            return False
        if not 1 <= interval <= 60000:
            return False
        self._interval = interval / 1000.
        return self.bindTarget(target)

    def activate(self):
        if self._worker is not None:
            return True
        if CORBA.is_nil(self.target()):
            return False
        self._stop.clear()
        worker = threading.Thread(target=self._run, name='Minimal-service-consumer', daemon=True)
        worker.start()
        self._worker = worker
        return True

    def _run(self):
        while not self._stop.is_set():
            try:
                print('Periodic Consumer received: ' + self.target().echo('tick'))
            except Exception as exc:
                print('Periodic Consumer: ' + str(exc))
            self._stop.wait(self._interval)

    def deactivate(self):
        self._stop.set()
        if self._worker is not None:
            self._worker.join()
            self._worker = None


def RegisterPeriodicEchoConsumer():
    rtm.ServiceConsumerFactory.instance().addFactory('minimal:Minimal::EchoService', Consumer)
