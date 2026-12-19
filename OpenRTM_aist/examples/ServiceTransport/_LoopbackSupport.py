"""Shared in-process request/reply registry for the two adapter examples."""

import threading
from omniORB import CORBA

_registry = {}
_registry_lock = threading.Lock()


class _Endpoint:
    def __init__(self, invoke):
        self.invoke = invoke
        self.condition = threading.Condition()
        self.accepting = True
        self.calls = 0

    def request(self, value):
        with self.condition:
            if not self.accepting:
                raise CORBA.COMM_FAILURE()
            self.calls += 1
        try:
            return self.invoke(value)
        finally:
            with self.condition:
                self.calls -= 1
                self.condition.notify_all()

    def close(self):
        with self.condition:
            self.accepting = False
            self.condition.wait_for(lambda: self.calls == 0)


def request(name: str, value: str) -> str:
    with _registry_lock:
        endpoint = _registry.get(name)
    if endpoint is None:
        raise CORBA.COMM_FAILURE()
    return endpoint.request(value)
