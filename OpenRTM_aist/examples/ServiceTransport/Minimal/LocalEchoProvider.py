##
# @file LocalEchoProvider.py
# @brief サービス相互運用のLocal Echo Providerを実装する。
#
import Minimal__POA
import OpenRTM_aist as rtm


##
# @if jp
# @class Echo
# @brief 文字列の要求と応答を実装するサンプルまたは検証用Servant。
# @else
# @brief Provide the Echo implementation.
# @endif
class Echo(Minimal__POA.EchoService):
    ##
    # @if jp
    # @brief 受信文字列をサンプル実装または外部のEcho受付へ渡し応答を返す。
    # @param value 呼び出し対象へ渡す要求値。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform echo for this service adapter.
    # @endif
    def echo(self, value):
        return 'local: ' + value


##
# @if jp
# @class Provider
# @brief EchoのローカルServantを提供するサンプルまたは検証用アダプター。
# @else
# @brief Provide the Provider implementation.
# @endif
class Provider(rtm.ServiceProviderBase):
    ##
    # @if jp
    # @brief 接続設定とRTC参照を検証してアダプターを初期化する。
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @return 初期化と型検証に成功した場合は真。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def init(self, properties):
        self.shutdown()
        self.activateServant(Echo())
        return True


##
# @if jp
# @brief Register Local Echo Provider のアダプターをファクトリーへ登録する。
# @else
# @brief Register the service adapter factories for Register Local Echo Provider.
# @endif
def RegisterLocalEchoProvider():
    rtm.ServiceProviderFactory.instance().addFactory('minimal:Minimal::EchoService', Provider)
