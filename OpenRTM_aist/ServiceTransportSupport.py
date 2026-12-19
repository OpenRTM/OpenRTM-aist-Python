#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Common POA registration and typed target ownership for service adapters.

Derived adapters must stop/drain their middleware before releasing references.
Lifecycle operations, including shutdown, are serialized by the caller.
"""

from omniORB import CORBA
import OpenRTM_aist
from .ServiceTransport import ServiceProvider, ServiceConsumer

__all__ = ['ServiceProviderBase', 'ServiceConsumerBase']


class ServiceProviderBase(ServiceProvider):
    def __init__(self) -> None:
        self._service_poa = None
        self._service_id = None
        self._service_servant = None
        self._service_reference = None
        self._service_active = False

    def __copy__(self):
        raise TypeError('Service adapter ownership cannot be copied')

    def __deepcopy__(self, memo):
        raise TypeError('Service adapter ownership cannot be copied')

    def __del__(self) -> None:
        self.releaseServant()

    def getObject(self):
        return self._service_reference

    def activateServant(self, servant) -> None:
        if servant is None:
            raise CORBA.BAD_PARAM()
        if self._service_servant is not None:
            raise CORBA.BAD_INV_ORDER()
        # Python's local-servant shortcut uses Manager.getPOA().
        self._service_poa = OpenRTM_aist.Manager.instance().getPOA()
        self._service_servant = servant
        try:
            self._service_id = self._service_poa.activate_object(servant)
            self._service_active = True
            self._service_reference = self._service_poa.id_to_reference(self._service_id)
        except Exception:
            self.releaseServant()
            raise

    def getServant(self):
        return self._service_servant

    def deactivateServant(self) -> None:
        if self._service_active:
            try:
                self._service_poa.deactivate_object(self._service_id)
            except Exception:
                pass
            self._service_active = False

    def releaseServant(self) -> None:
        self.deactivateServant()
        self._service_reference = None
        self._service_servant = None
        self._service_id = None
        self._service_poa = None

    def shutdown(self) -> None:
        self.releaseServant()


class ServiceConsumerBase(ServiceConsumer):
    """Pass a generated IDL interface class to validate incoming RTC targets."""

    def __init__(self, interface_type) -> None:
        self._service_interface = interface_type
        self._service_target = None

    def __copy__(self):
        raise TypeError('Service adapter ownership cannot be copied')

    def __deepcopy__(self, memo):
        raise TypeError('Service adapter ownership cannot be copied')

    def init(self, target, properties: 'OpenRTM_aist.Properties') -> bool:
        return self.bindTarget(target)

    def bindTarget(self, target) -> bool:
        self._service_target = None
        if CORBA.is_nil(target):
            return False
        self._service_target = target._narrow(self._service_interface)
        return not CORBA.is_nil(self._service_target)

    def target(self):
        return self._service_target

    def targetReference(self):
        return self._service_target

    def shutdown(self) -> None:
        try:
            self.deactivate()
        finally:
            self._service_target = None
