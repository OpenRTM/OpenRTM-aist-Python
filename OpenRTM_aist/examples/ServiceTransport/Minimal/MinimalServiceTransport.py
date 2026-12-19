"""Register the local provider and periodic consumer from the minimal sample."""
from LocalEchoProvider import RegisterLocalEchoProvider
from PeriodicEchoConsumer import RegisterPeriodicEchoConsumer


def MinimalServiceTransportInit(manager=None):
    RegisterLocalEchoProvider()
    RegisterPeriodicEchoConsumer()
