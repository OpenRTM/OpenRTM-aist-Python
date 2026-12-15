#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Middleware-independent extension points for request/reply services."""

import threading
from typing import Callable, Optional

from omniORB import CORBA
import OpenRTM_aist

__all__ = ["ServiceProvider", "ServiceConsumer", "ServiceProviderFactory",
           "ServiceConsumerFactory", "ServiceTransportInit"]


class ServiceProvider:
    """Bridge calls from an RTC consumer to an external service."""

    def init(self, properties: 'OpenRTM_aist.Properties') -> bool:
        raise NotImplementedError

    def getObject(self):
        raise NotImplementedError

    def shutdown(self) -> None:
        """Stop and drain calls, then release resources; must be idempotent."""
        raise NotImplementedError


class ServiceConsumer:
    """Bridge external service requests to an existing RTC provider."""

    def init(self, target, properties: 'OpenRTM_aist.Properties') -> bool:
        raise NotImplementedError

    def activate(self) -> bool:
        raise NotImplementedError

    def deactivate(self) -> None:
        """Stop accepting new requests and wait for in-flight calls."""
        raise NotImplementedError

    def shutdown(self) -> None:
        raise NotImplementedError


class _ServiceFactory(OpenRTM_aist.Factory):
    _instance_lock = threading.RLock()

    def __init__(self) -> None:
        super().__init__()
        self._objects = {}
        self._destructors = {}
        self._mutex = threading.RLock()

    @classmethod
    def instance(cls):
        with cls._instance_lock:
            if cls.__dict__.get('_instance') is None:
                cls._instance = cls()
            return cls._instance

    def addFactory(self, identifier: str, creator: Callable,
                   destructor: Optional[Callable] = None) -> int:
        with self._mutex:
            result = super().addFactory(identifier, creator)
            if result == self.FACTORY_OK:
                self._destructors[identifier] = destructor
            return result

    def removeFactory(self, identifier: str) -> int:
        with self._mutex:
            result = super().removeFactory(identifier)
            if result == self.FACTORY_OK:
                self._destructors.pop(identifier, None)
            return result

    def createObject(self, identifier: str):
        with self._mutex:
            entry = self._creators.get(identifier)
            if entry is None:
                return None
            creator, destructor = entry.creator, self._destructors[identifier]
        obj = creator()
        if obj is not None:
            with self._mutex:
                self._objects[id(obj)] = (obj, destructor)
        return obj

    def deleteObject(self, obj) -> int:
        with self._mutex:
            entry = self._objects.pop(id(obj), None)
        if entry is None:
            return self.NOT_FOUND
        # Destruction may drain middleware workers: never hold the factory lock.
        if entry[1] is not None:
            entry[1](obj)
        else:
            obj.shutdown()
        return self.FACTORY_OK


class ServiceProviderFactory(_ServiceFactory):
    """Factories keyed by 'transport:type_name', with 'transport' fallback."""


class ServiceConsumerFactory(_ServiceFactory):
    """Factories for external servers forwarding requests into RTCs."""


class _CorbaServiceProvider(ServiceProvider):
    def __init__(self) -> None:
        self._object = None

    def init(self, properties: 'OpenRTM_aist.Properties') -> bool:
        self.shutdown()
        endpoint = properties.getProperty('service.endpoint')
        if not endpoint:
            return False
        try:
            self._object = OpenRTM_aist.Manager.instance().getORB().string_to_object(endpoint)
            return not CORBA.is_nil(self._object)
        except CORBA.Exception:
            return False

    def getObject(self):
        # omniORBpy references are retained by Python reference counting.
        return self._object

    def shutdown(self) -> None:
        self._object = None


class _CorbaServiceConsumer(ServiceConsumer):
    def __init__(self) -> None:
        self._object = None

    def init(self, target, properties: 'OpenRTM_aist.Properties') -> bool:
        self._object = target
        return not CORBA.is_nil(target)

    def activate(self) -> bool:
        return not CORBA.is_nil(self._object)

    def deactivate(self) -> None:
        pass

    def shutdown(self) -> None:
        self._object = None


def ServiceTransportInit() -> None:
    """Register standard CORBA adapters without creating any endpoints."""
    ServiceProviderFactory.instance().addFactory('corba', _CorbaServiceProvider)
    ServiceConsumerFactory.instance().addFactory('corba', _CorbaServiceConsumer)
