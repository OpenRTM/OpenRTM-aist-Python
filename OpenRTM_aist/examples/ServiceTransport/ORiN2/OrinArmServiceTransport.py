##
# @file OrinArmServiceTransport.py
# @brief サービス相互運用のOrin Arm Service Transportを実装する。
#
"""JARA_ARM service providers for the ORiN2 CAO COBOTTA prototype."""

import threading

import ManipulatorCommonInterface_Common_idl  # noqa: F401
import ManipulatorCommonInterface_Middle_idl  # noqa: F401
import JARA_ARM
import JARA_ARM__POA
import OpenRTM_aist as rtm

from CobottaSession import CobottaSession, NoServo, StateError
from OrinPose import CartesianPose


_NO_OUTPUT = object()


##
# @if jp
# @brief JARA_ARMの結果コードと説明からRETURN_IDを生成する。
# @param code JARA_ARMの結果コード。
# @param message 結果の説明または検証用メッセージ。
# @return 結果コードと説明を持つRETURN_ID。
# @else
# @brief Perform result for this service adapter.
# @endif
def _result(code, message=''):
    return JARA_ARM.RETURN_ID(code, message)


##
# @if jp
# @class _ServantState
# @brief 共有セッションの参照とJARA_ARMの例外変換を管理する状態。
# @else
# @brief Provide the Servant State implementation.
# @endif
class _ServantState:
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param session 共有する外部接続セッション。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, session):
        self.session = session
        self.lock = threading.RLock()

    ##
    # @if jp
    # @brief Servantから共有セッションを切り離して利用権を返す。
    # @else
    # @brief Perform detach for this service adapter.
    # @endif
    def detach(self):
        with self.lock:
            session, self.session = self.session, None
        if session is not None:
            session.release()

    ##
    # @if jp
    # @brief セッション操作を実行し例外をJARA_ARMの結果コードへ変換する。
    # @param operation 実行する操作または操作名。
    # @param default 値を返す操作の出力初期値。未指定なら結果コードのみを返す。
    # @return 操作結果コード。出力付きの操作では結果コードと出力値。
    # @else
    # @brief Perform perform for this service adapter.
    # @endif
    def perform(self, operation, default=_NO_OUTPUT):
        with self.lock:
            value = default
            if self.session is None:
                result = _result(JARA_ARM.STATUS_ERR, 'Connector has been disconnected')
            else:
                try:
                    returned = operation()
                    if default is not _NO_OUTPUT:
                        value = returned
                    result = _result(JARA_ARM.OK)
                except StateError as exc:
                    result = _result(JARA_ARM.STATUS_ERR, str(exc))
                except NoServo as exc:
                    result = _result(JARA_ARM.NOT_SV_ON_ERR, str(exc))
                except ValueError as exc:
                    result = _result(JARA_ARM.VALUE_ERR, str(exc))
                except Exception as exc:
                    result = _result(JARA_ARM.NG, str(exc))
        return result if default is _NO_OUTPUT else (result, value)


##
# @if jp
# @class CommonServant
# @brief ロボットアーム共通インターフェースのCommon操作をCAOへ転送するServant。
# @else
# @brief Provide the Common Servant implementation.
# @endif
class CommonServant(_ServantState, JARA_ARM__POA.ManipulatorCommonInterface_Common):
    ##
    # @if jp
    # @brief 動作許可を検証してサーボを投入する。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform servo ON for this service adapter.
    # @endif
    def servoON(self):
        return self.perform(lambda: self.session.servo(True))

    ##
    # @if jp
    # @brief 動作許可を検証してサーボを切る。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform servo OFF for this service adapter.
    # @endif
    def servoOFF(self):
        return self.perform(lambda: self.session.servo(False))

    ##
    # @if jp
    # @brief 現在の関節角と操作結果コードを返す。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform get Feedback Pos Joint for this service adapter.
    # @endif
    def getFeedbackPosJoint(self):
        return self.perform(lambda: self.session.joints(), [])


##
# @if jp
# @class MiddleServant
# @brief ロボットアーム共通インターフェースのMiddle操作をCAOへ転送するServant。
# @else
# @brief Provide the Middle Servant implementation.
# @endif
class MiddleServant(_ServantState, JARA_ARM__POA.ManipulatorCommonInterface_Middle):
    ##
    # @if jp
    # @brief 新規受付や動作を停止し処理中操作の終了を待つ。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform stop for this service adapter.
    # @endif
    def stop(self):
        return self.perform(lambda: self.session.halt())

    ##
    # @if jp
    # @brief 関節動作の速度比を設定し操作結果を返す。
    # @param ratio 速度比（%）。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform set Speed Joint for this service adapter.
    # @endif
    def setSpeedJoint(self, ratio):
        return self.perform(lambda: self.session.speed(ratio))

    ##
    # @if jp
    # @brief 直交動作の速度比を設定し操作結果を返す。
    # @param ratio 速度比（%）。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform set Speed Cartesian for this service adapter.
    # @endif
    def setSpeedCartesian(self, ratio):
        return self.perform(lambda: self.session.speedCartesian(ratio))

    ##
    # @if jp
    # @brief 絶対関節角へPTP移動し操作結果を返す。
    # @param joints 6軸の関節角（rad）。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform move PTPJoint Abs for this service adapter.
    # @endif
    def movePTPJointAbs(self, joints):
        return self.perform(lambda: self.session.move(joints))

    ##
    # @if jp
    # @brief 相対関節角によるPTP移動を実行し操作結果を返す。
    # @param joints 6軸の関節角（rad）。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform move PTPJoint Rel for this service adapter.
    # @endif
    def movePTPJointRel(self, joints):
        return self.perform(lambda: self.session.moveRelative(joints))

    ##
    # @if jp
    # @brief JARA_ARMの直交姿勢を内部表現へ変換して移動する。
    # @param pose 直交姿勢の行列と姿勢フラグ。
    # @param linear 直線移動または直交速度を使用する場合は真。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform move Cartesian for this service adapter.
    # @endif
    def _moveCartesian(self, pose, linear):
        return self.perform(lambda: self.session.moveCartesian(
            CartesianPose([list(row) for row in pose.carPos], pose.structFlag), linear))

    ##
    # @if jp
    # @brief 指定した絶対直交姿勢へPTP移動する。
    # @param pose 直交姿勢の行列と姿勢フラグ。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform move PTPCartesian Abs for this service adapter.
    # @endif
    def movePTPCartesianAbs(self, pose):
        return self._moveCartesian(pose, False)

    ##
    # @if jp
    # @brief 指定した絶対直交姿勢へ直線移動する。
    # @param pose 直交姿勢の行列と姿勢フラグ。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform move Linear Cartesian Abs for this service adapter.
    # @endif
    def moveLinearCartesianAbs(self, pose):
        return self._moveCartesian(pose, True)

    ##
    # @if jp
    # @brief 現在の直交姿勢をJARA_ARMの結果コードとともに返す。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform get Feedback Pos Cartesian for this service adapter.
    # @endif
    def getFeedbackPosCartesian(self):
        ##
        # @if jp
        # @brief 専用セッションで現在の直交姿勢をJARA_ARMの結果コードとともに返す処理を実行する。
        # @return 呼び出し先の操作結果または検証用の生成物。
        # @else
        # @brief Execute the operation for get Feedback Pos Cartesian.
        # @endif
        def operation():
            pose = self.session.cartesian()
            return JARA_ARM.CarPosWithElbow(pose.matrix, 0., pose.figure)
        return self.perform(operation, JARA_ARM.CarPosWithElbow([[0.] * 4 for _ in range(3)], 0., 0))

    ##
    # @if jp
    # @brief 6軸のホーム関節角を検証して保持する。
    # @param joints 6軸の関節角（rad）。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform set Home for this service adapter.
    # @endif
    def setHome(self, joints):
        return self.perform(lambda: self.session.setHome(joints))

    ##
    # @if jp
    # @brief ホーム関節角をJARA_ARMの結果コードとともに返す。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform get Home for this service adapter.
    # @endif
    def getHome(self):
        return self.perform(lambda: self.session.home(), [])

    ##
    # @if jp
    # @brief 保持しているホーム関節角へ移動する。
    # @return JARA_ARMの操作結果コード。取得操作では結果コードと取得値。
    # @else
    # @brief Perform go Home for this service adapter.
    # @endif
    def goHome(self):
        return self.perform(lambda: self.session.goHome())


##
# @if jp
# @brief 未対応のIDL操作へNOT_IMPLEMENTEDと必要な出力初期値を返す関数を生成する。
# @param name 端点、設定または操作の識別名。
# @param outputs 未対応操作に必要な出力初期値を生成する任意の関数。
# @return NOT_IMPLEMENTEDを返すIDL操作の実装関数。
# @else
# @brief Perform unsupported for this service adapter.
# @endif
def _unsupported(name, outputs=None):
    ##
    # @if jp
    # @brief 未対応操作の結果コードと出力初期値を返す。
    # @param args 呼び出し先または例外フックへ渡す引数。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Execute the operation for unsupported.
    # @endif
    def operation(self, *args):
        result = _result(JARA_ARM.NOT_IMPLEMENTED, name + ' is not implemented by this prototype')
        return result if outputs is None else (result, *outputs())
    operation.__name__ = name
    return operation


for _name in ('clearAlarms', 'setSoftLimitJoint'):
    setattr(CommonServant, _name, _unsupported(_name))
for _name, _outputs in {
        'getActiveAlarm': lambda: ([],),
        'getSoftLimitJoint': lambda: ([],),
        'getState': lambda: (0,),
        'getManipInfo': lambda: (JARA_ARM.ManipInfo('', '', 0, 0, False),)
}.items():
    setattr(CommonServant, _name, _unsupported(_name, _outputs))
for _name in ('closeGripper', 'moveGripper', 'moveLinearCartesianRel', 'movePTPCartesianRel',
              'openGripper', 'pause', 'resume', 'setAccelTimeCartesian', 'setAccelTimeJoint',
              'setBaseOffset', 'setControlPointOffset', 'setMaxSpeedCartesian', 'setMaxSpeedJoint',
              'setMinAccelTimeCartesian', 'setMinAccelTimeJoint', 'setSoftLimitCartesian',
              'moveCircularCartesianAbs', 'moveCircularCartesianRel'):
    setattr(MiddleServant, _name, _unsupported(_name))
for _name, _outputs in {
        'getBaseOffset': lambda: ([[0.] * 4 for _ in range(3)],),
        'getMaxSpeedCartesian': lambda: (JARA_ARM.CartesianSpeed(0., 0.),),
        'getMaxSpeedJoint': lambda: ([],),
        'getMinAccelTimeCartesian': lambda: (0.,),
        'getMinAccelTimeJoint': lambda: (0.,),
        'getSoftLimitCartesian': lambda: tuple(JARA_ARM.LimitValue(0., 0.) for _ in range(3))
}.items():
    setattr(MiddleServant, _name, _unsupported(_name, _outputs))


##
# @if jp
# @class _Provider
# @brief 型付きのローカルServantと外部クライアントを所有するProvider。
# @else
# @brief Provide the Provider implementation.
# @endif
class _Provider(rtm.ServiceProviderBase):
    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param servant_type 生成する型付きServantのクラス。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, servant_type):
        super().__init__()
        self.servant_type = servant_type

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
    # @param properties 接続先や通信方式を含むアダプター設定。
    # @return 初期化と型検証に成功した場合は真。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def init(self, properties):
        self.shutdown()
        session = None
        servant = None
        try:
            session = CobottaSession.acquire(properties)
            servant = self.servant_type(session)
            try:
                self.activateServant(servant)
            except Exception:
                servant.detach()
                raise
            return True
        except Exception:
            if session is not None and servant is None:
                session.release()
            self.shutdown()
            return False

    ##
    # @if jp
    # @brief 新規受付と処理中呼び出しを停止し通信資源と参照を解放する。
    # @else
    # @brief Perform shutdown for this service adapter.
    # @endif
    def shutdown(self):
        servant = self.getServant()
        self.deactivateServant()
        if servant is not None:
            servant.detach()
        super().shutdown()


##
# @if jp
# @brief Orin Arm Service Transport のアダプターをファクトリーへ登録する。
# @param manager ファクトリーを使用するManager。
# @else
# @brief Register the service adapter factories for Orin Arm Service Transport Init.
# @endif
def OrinArmServiceTransportInit(manager=None):
    factory = rtm.ServiceProviderFactory.instance()
    factory.addFactory('orin2:JARA_ARM::ManipulatorCommonInterface_Common', lambda: _Provider(CommonServant))
    factory.addFactory('orin2:JARA_ARM::ManipulatorCommonInterface_Middle', lambda: _Provider(MiddleServant))
