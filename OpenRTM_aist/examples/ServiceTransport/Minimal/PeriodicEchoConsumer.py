##
# @file PeriodicEchoConsumer.py
# @brief サービス相互運用のPeriodic Echo Consumerを実装する。
#
import threading
from omniORB import CORBA
import Minimal
import OpenRTM_aist as rtm


##
# @if jp
# @class Consumer
# @brief RTCのEcho Providerを呼び出すサンプルまたは検証用アダプター。
# @else
# @brief Provide the Consumer implementation.
# @endif
class Consumer(rtm.ServiceConsumerBase):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self):
        super().__init__(Minimal.EchoService)
        self._interval = 0.5
        self._stop = threading.Event()
        self._worker = None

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
        try:
            interval = int(properties.getProperty('service.interval_ms', '500'))
        except ValueError:
            return False
        if not 1 <= interval <= 60000:
            return False
        self._interval = interval / 1000.
        return self.bindTarget(target)

    ##
    # @if jp
    # @brief 保持しているRTC参照への外部要求受付を開始する。
    # @return 受付を開始できる場合は真。
    # @else
    # @brief Perform activate for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 専用ワーカーで定期呼び出しまたは登録された操作を実行する。
    # @else
    # @brief Perform run for this service adapter.
    # @endif
    def _run(self):
        while not self._stop.is_set():
            try:
                print('Periodic Consumer received: ' + self.target().echo('tick'))
            except Exception as exc:
                print('Periodic Consumer: ' + str(exc))
            self._stop.wait(self._interval)

    ##
    # @if jp
    # @brief 外部要求の受付を停止して処理中の呼び出しを待つ。
    # @else
    # @brief Perform deactivate for this service adapter.
    # @endif
    def deactivate(self):
        self._stop.set()
        if self._worker is not None:
            self._worker.join()
            self._worker = None


##
# @if jp
# @brief Register Periodic Echo Consumer のアダプターをファクトリーへ登録する。
# @else
# @brief Register the service adapter factories for Register Periodic Echo Consumer.
# @endif
def RegisterPeriodicEchoConsumer():
    rtm.ServiceConsumerFactory.instance().addFactory('minimal:Minimal::EchoService', Consumer)
