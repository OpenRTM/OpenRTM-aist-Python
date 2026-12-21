#!/usr/bin/env python3
# -*- coding: utf-8 -*-
##
# @file ServiceTransport.py
# @brief サービス相互運用のService Transportを実装する。
#
"""Middleware-independent extension points for request/reply services."""

import threading
from typing import Callable, Optional

from omniORB import CORBA
import OpenRTM_aist

__all__ = ["ServiceProvider", "ServiceConsumer", "ServiceProviderFactory",
           "ServiceConsumerFactory", "ServiceTransportInit"]


##
# @if jp
# @class ServiceProvider
# @brief RTC Consumerから外部サービスを呼び出すための拡張インターフェース。
# @else
# @brief Bridge calls from an RTC consumer to an external service.
# @endif
class ServiceProvider:
    """Bridge calls from an RTC consumer to an external service."""

    ##
    # @if jp
    # @brief 接続設定とRTC参照を検証してアダプターを初期化する。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def init(self, properties: 'OpenRTM_aist.Properties') -> bool:
        raise NotImplementedError

    ##
    # @if jp
    # @brief RTC Consumerに設定するCORBAオブジェクト参照を返す。
    # @else
    # @brief Perform get Object for this service adapter.
    # @endif
    def getObject(self):
        raise NotImplementedError

    ##
    # @if jp
    # @brief 新規受付と処理中呼び出しを停止し通信資源と参照を解放する。
    # @else
    # @brief Stop and drain calls, then release resources; must be idempotent.
    # @endif
    def shutdown(self) -> None:
        """Stop and drain calls, then release resources; must be idempotent."""
        raise NotImplementedError


##
# @if jp
# @class ServiceConsumer
# @brief 外部要求をRTC Providerへ転送するための拡張インターフェース。
# @else
# @brief Bridge external service requests to an existing RTC provider.
# @endif
class ServiceConsumer:
    """Bridge external service requests to an existing RTC provider."""

    ##
    # @if jp
    # @brief 接続設定とRTC参照を検証してアダプターを初期化する。
    # @param target 呼び出し先のRTCサービス参照。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def init(self, target, properties: 'OpenRTM_aist.Properties') -> bool:
        raise NotImplementedError

    ##
    # @if jp
    # @brief 保持しているRTC参照への外部要求受付を開始する。
    # @else
    # @brief Perform activate for this service adapter.
    # @endif
    def activate(self) -> bool:
        raise NotImplementedError

    ##
    # @if jp
    # @brief 外部要求の受付を停止して処理中の呼び出しを待つ。
    # @else
    # @brief Stop accepting new requests and wait for in-flight calls.
    # @endif
    def deactivate(self) -> None:
        """Stop accepting new requests and wait for in-flight calls."""
        raise NotImplementedError

    ##
    # @if jp
    # @brief 新規受付と処理中呼び出しを停止し通信資源と参照を解放する。
    # @else
    # @brief Perform shutdown for this service adapter.
    # @endif
    def shutdown(self) -> None:
        raise NotImplementedError


##
# @if jp
# @class _ServiceFactory
# @brief 生成物と破棄関数の所有権を管理する共有ファクトリー。
# @else
# @brief Provide the Service Factory implementation.
# @endif
class _ServiceFactory(OpenRTM_aist.Factory):
    _instance_lock = threading.RLock()

    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self) -> None:
        super().__init__()
        self._objects = {}
        self._destructors = {}
        self._mutex = threading.RLock()

    ##
    # @if jp
    # @brief クラスごとに共有するファクトリーのインスタンスを取得する。
    # @return 対象クラスの共有ファクトリー。
    # @else
    # @brief Perform instance for this service adapter.
    # @endif
    @classmethod
    def instance(cls):
        with cls._instance_lock:
            if cls.__dict__.get('_instance') is None:
                cls._instance = cls()
            return cls._instance

    ##
    # @if jp
    # @brief 識別子に対応する生成関数と任意の破棄関数を登録する。
    # @param identifier ファクトリーの登録識別子。
    # @param creator アダプターを生成する関数。
    # @param destructor 任意の破棄関数。省略時はshutdownを使用。
    # @return ファクトリー登録の結果コード。
    # @else
    # @brief Perform add Factory for this service adapter.
    # @endif
    def addFactory(self, identifier: str, creator: Callable,
                   destructor: Optional[Callable] = None) -> int:
        with self._mutex:
            result = super().addFactory(identifier, creator)
            if result == self.FACTORY_OK:
                self._destructors[identifier] = destructor
            return result

    ##
    # @if jp
    # @brief 識別子に対応する生成関数と破棄関数の登録を解除する。
    # @param identifier ファクトリーの登録識別子。
    # @return ファクトリー登録解除の結果コード。
    # @else
    # @brief Perform remove Factory for this service adapter.
    # @endif
    def removeFactory(self, identifier: str) -> int:
        with self._mutex:
            result = super().removeFactory(identifier)
            if result == self.FACTORY_OK:
                self._destructors.pop(identifier, None)
            return result

    ##
    # @if jp
    # @brief 登録済み生成関数を呼び出し生成物の所有権を記録する。
    # @param identifier ファクトリーの登録識別子。
    # @return 生成したアダプター。未登録ならNone。
    # @else
    # @brief Perform create Object for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 生成物を登録から外しファクトリーロックを解放してから破棄する。
    # @param obj このファクトリーで生成したアダプター。
    # @return 破棄の結果コード。未管理の生成物ならNOT_FOUND。
    # @else
    # @brief Perform delete Object for this service adapter.
    # @endif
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


##
# @if jp
# @class ServiceProviderFactory
# @brief 通信方式とサービス型をキーとするProviderファクトリー。
# @else
# @brief Factories keyed by 'transport:type_name', with 'transport' fallback.
# @endif
class ServiceProviderFactory(_ServiceFactory):
    """Factories keyed by 'transport:type_name', with 'transport' fallback."""


##
# @if jp
# @class ServiceConsumerFactory
# @brief 通信方式とサービス型をキーとするConsumerファクトリー。
# @else
# @brief Factories for external servers forwarding requests into RTCs.
# @endif
class ServiceConsumerFactory(_ServiceFactory):
    """Factories for external servers forwarding requests into RTCs."""


##
# @if jp
# @class _CorbaServiceProvider
# @brief IORなどの接続先からCORBA参照を取得する標準Provider。
# @else
# @brief Provide the Corba Service Provider implementation.
# @endif
class _CorbaServiceProvider(ServiceProvider):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self) -> None:
        self._object = None

    ##
    # @if jp
    # @brief 接続設定とRTC参照を検証してアダプターを初期化する。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @return 初期化と型検証に成功した場合は真。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief RTC Consumerに設定するCORBAオブジェクト参照を返す。
    # @return 保持するCORBA参照。未設定の場合はNone。
    # @else
    # @brief Perform get Object for this service adapter.
    # @endif
    def getObject(self):
        # omniORBpy references are retained by Python reference counting.
        return self._object

    ##
    # @if jp
    # @brief 新規受付と処理中呼び出しを停止し通信資源と参照を解放する。
    # @else
    # @brief Perform shutdown for this service adapter.
    # @endif
    def shutdown(self) -> None:
        self._object = None


##
# @if jp
# @class _CorbaServiceConsumer
# @brief 既存RTCのCORBA参照を保持する標準Consumer。
# @else
# @brief Provide the Corba Service Consumer implementation.
# @endif
class _CorbaServiceConsumer(ServiceConsumer):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self) -> None:
        self._object = None

    ##
    # @if jp
    # @brief 接続設定とRTC参照を検証してアダプターを初期化する。
    # @param target 呼び出し先のRTCサービス参照。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @return 初期化と型検証に成功した場合は真。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def init(self, target, properties: 'OpenRTM_aist.Properties') -> bool:
        self._object = target
        return not CORBA.is_nil(target)

    ##
    # @if jp
    # @brief 保持しているRTC参照への外部要求受付を開始する。
    # @return 受付を開始できる場合は真。
    # @else
    # @brief Perform activate for this service adapter.
    # @endif
    def activate(self) -> bool:
        return not CORBA.is_nil(self._object)

    ##
    # @if jp
    # @brief 標準CORBA Consumerには外部受付がないため停止操作は行わない。
    # @else
    # @brief No external middleware endpoint needs deactivation for a CORBA reference.
    # @endif
    def deactivate(self) -> None:
        pass

    ##
    # @if jp
    # @brief 新規受付と処理中呼び出しを停止し通信資源と参照を解放する。
    # @else
    # @brief Perform shutdown for this service adapter.
    # @endif
    def shutdown(self) -> None:
        self._object = None


##
# @if jp
# @brief Service Transport のアダプターをファクトリーへ登録する。
# @else
# @brief Register the service adapter factories for Service Transport Init.
# @endif
def ServiceTransportInit() -> None:
    """Register standard CORBA adapters without creating any endpoints."""
    ServiceProviderFactory.instance().addFactory('corba', _CorbaServiceProvider)
    ServiceConsumerFactory.instance().addFactory('corba', _CorbaServiceConsumer)
