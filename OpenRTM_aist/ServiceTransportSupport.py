#!/usr/bin/env python3
# -*- coding: utf-8 -*-
##
# @file ServiceTransportSupport.py
# @brief サービス相互運用のService Transport Supportを実装する。
#
"""Common POA registration and typed target ownership for service adapters.

Derived adapters must stop/drain their middleware before releasing references.
Lifecycle operations, including shutdown, are serialized by the caller.
"""

from omniORB import CORBA
import OpenRTM_aist
from .ServiceTransport import ServiceProvider, ServiceConsumer

__all__ = ['ServiceProviderBase', 'ServiceConsumerBase']


##
# @if jp
# @class ServiceProviderBase
# @brief POA登録、ServantとCORBA参照の所有権を管理するProvider基底クラス。
# @else
# @brief Provide the Service Provider Base implementation.
# @endif
class ServiceProviderBase(ServiceProvider):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self) -> None:
        self._service_poa = None
        self._service_id = None
        self._service_servant = None
        self._service_reference = None
        self._service_active = False

    ##
    # @if jp
    # @brief 通信資源の所有権が複製されることを防ぐためコピーを拒否する。
    # @exception TypeError 通信資源の所有権のコピーは禁止されている。
    # @else
    # @brief Perform copy for this service adapter.
    # @endif
    def __copy__(self):
        raise TypeError('Service adapter ownership cannot be copied')

    ##
    # @if jp
    # @brief 通信資源の所有権が複製されることを防ぐため深いコピーを拒否する。
    # @param memo deepcopyから渡される複製先の対応表。
    # @exception TypeError 通信資源の所有権のコピーは禁止されている。
    # @else
    # @brief Perform deepcopy for this service adapter.
    # @endif
    def __deepcopy__(self, memo):
        raise TypeError('Service adapter ownership cannot be copied')

    ##
    # @if jp
    # @brief 所有している通信資源と参照を解放する。
    # @else
    # @brief Perform del for this service adapter.
    # @endif
    def __del__(self) -> None:
        self.releaseServant()

    ##
    # @if jp
    # @brief RTC Consumerに設定するCORBAオブジェクト参照を返す。
    # @return 保持するCORBA参照。未設定の場合はNone。
    # @else
    # @brief Perform get Object for this service adapter.
    # @endif
    def getObject(self):
        return self._service_reference

    ##
    # @if jp
    # @brief ServantをManagerのPOAへ登録してCORBA参照を保持する。
    # @param servant POAへ登録するローカルServant。
    # @else
    # @brief Perform activate Servant for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 所有しているローカルServantを取得する。
    # @return 保持するServant。未設定の場合はNone。
    # @else
    # @brief Perform get Servant for this service adapter.
    # @endif
    def getServant(self):
        return self._service_servant

    ##
    # @if jp
    # @brief 所有しているServantのPOA登録を解除する。
    # @else
    # @brief Perform deactivate Servant for this service adapter.
    # @endif
    def deactivateServant(self) -> None:
        if self._service_active:
            try:
                self._service_poa.deactivate_object(self._service_id)
            except Exception:
                pass
            self._service_active = False

    ##
    # @if jp
    # @brief POA登録を解除しServantとCORBA参照の所有権を解放する。
    # @else
    # @brief Perform release Servant for this service adapter.
    # @endif
    def releaseServant(self) -> None:
        self.deactivateServant()
        self._service_reference = None
        self._service_servant = None
        self._service_id = None
        self._service_poa = None

    ##
    # @if jp
    # @brief 新規受付と処理中呼び出しを停止し通信資源と参照を解放する。
    # @else
    # @brief Perform shutdown for this service adapter.
    # @endif
    def shutdown(self) -> None:
        self.releaseServant()


##
# @if jp
# @class ServiceConsumerBase
# @brief RTC参照の型検証と保持を行うConsumer基底クラス。
# @else
# @brief Pass a generated IDL interface class to validate incoming RTC targets.
# @endif
class ServiceConsumerBase(ServiceConsumer):
    """Pass a generated IDL interface class to validate incoming RTC targets."""

    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param interface_type サービスの型または通信方式の識別子。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, interface_type) -> None:
        self._service_interface = interface_type
        self._service_target = None

    ##
    # @if jp
    # @brief 通信資源の所有権が複製されることを防ぐためコピーを拒否する。
    # @exception TypeError 通信資源の所有権のコピーは禁止されている。
    # @else
    # @brief Perform copy for this service adapter.
    # @endif
    def __copy__(self):
        raise TypeError('Service adapter ownership cannot be copied')

    ##
    # @if jp
    # @brief 通信資源の所有権が複製されることを防ぐため深いコピーを拒否する。
    # @param memo deepcopyから渡される複製先の対応表。
    # @exception TypeError 通信資源の所有権のコピーは禁止されている。
    # @else
    # @brief Perform deepcopy for this service adapter.
    # @endif
    def __deepcopy__(self, memo):
        raise TypeError('Service adapter ownership cannot be copied')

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
        return self.bindTarget(target)

    ##
    # @if jp
    # @brief RTCのCORBA参照を指定インターフェースへnarrowして保持する。
    # @param target 呼び出し先のRTCサービス参照。
    # @return 参照がnilでなく指定のIDL型へnarrowできた場合は真。
    # @else
    # @brief Perform bind Target for this service adapter.
    # @endif
    def bindTarget(self, target) -> bool:
        self._service_target = None
        if CORBA.is_nil(target):
            return False
        self._service_target = target._narrow(self._service_interface)
        return not CORBA.is_nil(self._service_target)

    ##
    # @if jp
    # @brief 検証済みのRTCサービス参照を取得する。
    # @return 保持するRTCサービス参照。未設定の場合はNone。
    # @else
    # @brief Perform target for this service adapter.
    # @endif
    def target(self):
        return self._service_target

    ##
    # @if jp
    # @brief 保持しているRTCサービスのCORBA参照を取得する。
    # @return 保持するRTCサービス参照。
    # @else
    # @brief Perform target Reference for this service adapter.
    # @endif
    def targetReference(self):
        return self._service_target

    ##
    # @if jp
    # @brief 新規受付と処理中呼び出しを停止し通信資源と参照を解放する。
    # @else
    # @brief Perform shutdown for this service adapter.
    # @endif
    def shutdown(self) -> None:
        try:
            self.deactivate()
        finally:
            self._service_target = None
