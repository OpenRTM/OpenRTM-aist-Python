##
# @file MinimalServiceTransport.py
# @brief サービス相互運用のMinimal Service Transportを実装する。
#
"""Register the local provider and periodic consumer from the minimal sample."""
from LocalEchoProvider import RegisterLocalEchoProvider
from PeriodicEchoConsumer import RegisterPeriodicEchoConsumer


##
# @if jp
# @brief Minimal Service Transport のアダプターをファクトリーへ登録する。
# @param manager ファクトリーを使用するManager。
# @else
# @brief Register the service adapter factories for Minimal Service Transport Init.
# @endif
def MinimalServiceTransportInit(manager=None):
    RegisterLocalEchoProvider()
    RegisterPeriodicEchoConsumer()
