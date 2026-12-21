##
# @file _LoopbackSupport.py
# @brief サービス相互運用のLoopback Supportを実装する。
#
"""Shared in-process request/reply registry for the two adapter examples."""

import threading
from omniORB import CORBA

_registry = {}
_registry_lock = threading.Lock()


##
# @if jp
# @class _Endpoint
# @brief 同一プロセス内の要求受付と処理中呼び出し数を管理する端点。
# @else
# @brief Provide the Endpoint implementation.
# @endif
class _Endpoint:
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param invoke 既存RTCへ要求を転送する関数。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, invoke):
        self.invoke = invoke
        self.condition = threading.Condition()
        self.accepting = True
        self.calls = 0

    ##
    # @if jp
    # @brief 登録された受付へ要求を転送して応答を待つ。
    # @param value 呼び出し対象へ渡す要求値。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform request for this service adapter.
    # @endif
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

    ##
    # @if jp
    # @brief 新規操作を停止して所有する接続と資源を解放する。
    # @else
    # @brief Perform close for this service adapter.
    # @endif
    def close(self):
        with self.condition:
            self.accepting = False
            self.condition.wait_for(lambda: self.calls == 0)


##
# @if jp
# @brief 登録された受付へ要求を転送して応答を待つ。
# @param name 端点、設定または操作の識別名。
# @param value 呼び出し対象へ渡す要求値。
# @return 呼び出し先の操作結果または検証用の生成物。
# @else
# @brief Perform request for this service adapter.
# @endif
def request(name: str, value: str) -> str:
    with _registry_lock:
        endpoint = _registry.get(name)
    if endpoint is None:
        raise CORBA.COMM_FAILURE()
    return endpoint.request(value)
