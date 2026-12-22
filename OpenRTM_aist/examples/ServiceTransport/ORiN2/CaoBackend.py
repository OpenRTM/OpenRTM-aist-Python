##
# @file CaoBackend.py
# @brief サービス相互運用のCao Backendを実装する。
#
"""Optional pywin32 CAO backend. All methods run on CobottaSession's worker."""

import sys
import uuid

from OrinPose import cartesianCommand, fromRC8Transform, relativeJointCommand
from CobottaSession import StateError


##
# @if jp
# @class CaoBackend
# @brief 専用ワーカーからORiN2 CAOのCOMオブジェクトを操作するバックエンド。
# @else
# @brief Provide the Cao Backend implementation.
# @endif
class CaoBackend:
    ##
    # @if jp
    # @brief ワーカー開始前にCOM依存を準備してバックエンドの生成関数を返す。
    # @return ワーカー上でバックエンドを生成する関数。
    # @else
    # @brief Perform prepare for this service adapter.
    # @endif
    @classmethod
    def prepare(cls):
        if sys.platform != 'win32':
            raise RuntimeError('CAO backend requires Windows')
        # pythoncom's first import initializes its importing thread as STA by
        # default. Load it before creating our MTA worker; no CAO objects here.
        import pythoncom
        from win32com.client import DispatchEx, VARIANT
        return lambda: cls(pythoncom, DispatchEx, VARIANT)

    ##
    # @if jp
    # @brief 状態、同期機構と通信資源の所有情報を初期化する。
    # @param com COMの初期化と型定数を提供するpythoncom。
    # @param dispatch CAOオブジェクトを生成するDispatchEx関数。
    # @param variant CAO引数のVARIANT生成関数。
    # @else
    # @brief Perform init for this service adapter.
    # @endif
    def __init__(self, com, dispatch, variant):
        self.com, self.dispatch, self.variant = com, dispatch, variant
        self.engine = self.workspace = self.controller = self.robot = None
        self.initialized = self.authority = self.motor = False
        self.controller_name = ''

    ##
    # @if jp
    # @brief 指定した設定でバックエンドの接続を準備する。
    # @param config 検証済みのORiN2接続設定。
    # @else
    # @brief Perform open for this service adapter.
    # @endif
    def open(self, config):
        pythoncom, VARIANT = self.com, self.variant
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
        self.initialized = True
        self.empty = VARIANT(pythoncom.VT_EMPTY, None)
        self.engine = self.dispatch('CAO.CaoEngine', clsctx=pythoncom.CLSCTX_LOCAL_SERVER)
        self.workspace = self.engine.Workspaces.Item(0)
        self.controller_name = 'OpenRTM_' + uuid.uuid4().hex
        options = 'WPJ={' + config.project + '}' if config.project else 'Server=' + config.server
        self.controller = self.workspace.AddController(
            self.controller_name, 'CaoProv.DENSO.RC8', '', options)
        self.robot = self.controller.AddRobot(config.robot, '')

    ##
    # @if jp
    # @brief 整数列をCAO操作用のVT_ARRAYとVT_I4のVARIANTへ変換する。
    # @param values 変換する数値列または設定値の集合。
    # @return 呼び出し先の操作結果または検証用の生成物。
    # @else
    # @brief Perform integers for this service adapter.
    # @endif
    def _integers(self, values):
        return self.variant(self.com.VT_ARRAY | self.com.VT_I4, values)

    ##
    # @if jp
    # @brief 新規操作を停止して所有する接続と資源を解放する。
    # @else
    # @brief Perform close for this service adapter.
    # @endif
    def close(self):
        if self.robot is not None and self.authority:
            for operation in (self.halt, lambda: self.servo(False),
                              lambda: self.robot.Execute('GiveArm', self.empty)):
                try:
                    operation()
                except Exception:
                    pass
        self.authority = self.motor = False
        self.robot = None
        if self.controller is not None:
            try:
                self.controller.Robots.Clear()
            except Exception:
                pass
        self.controller = None
        if self.workspace is not None and self.controller_name:
            try:
                self.workspace.Controllers.Remove(self.controller_name)
            except Exception:
                pass
        self.workspace = self.engine = None
        self.controller_name = ''
        if self.initialized:
            self.com.CoUninitialize()
            self.initialized = False

    ##
    # @if jp
    # @brief 必要な制御権を取得してサーボの投入状態を設定する。
    # @param on サーボを投入する場合は真。
    # @else
    # @brief Perform servo for this service adapter.
    # @endif
    def servo(self, on):
        if on and not self.authority:
            self.robot.Execute('TakeArm', self._integers([0, 1]))
            self.authority = True
        self.robot.Execute('Motor', self._integers([1 if on else 0, 0]))
        self.motor = on

    ##
    # @if jp
    # @brief 現在の関節角を取得する（deg）。
    # @return 6軸の関節角（deg）。
    # @else
    # @brief Perform joints for this service adapter.
    # @endif
    def joints(self):
        values = list(self.robot.Execute('CurJnt', self.empty))
        if len(values) < 6:
            raise RuntimeError('CurJnt has fewer than six axes')
        return values[:6]

    ##
    # @if jp
    # @brief 指定した関節角へ絶対PTP移動する。
    # @param degrees 6軸の関節角または相対角度（deg）。
    # @else
    # @brief Perform move for this service adapter.
    # @endif
    def move(self, degrees):
        pose = '@0 J(' + ','.join(format(v, '.17g') for v in degrees) + ')'
        self.robot.Move(1, pose, 'Next')

    ##
    # @if jp
    # @brief 関節動作の速度比を設定する。
    # @param ratio 速度比（%）。
    # @else
    # @brief Perform speed for this service adapter.
    # @endif
    def speed(self, ratio):
        self.robot.Speed(0, self.variant(self.com.VT_R4, float(ratio)))

    ##
    # @if jp
    # @brief ロボットの動作を停止する。
    # @else
    # @brief Perform halt for this service adapter.
    # @endif
    def halt(self):
        self.robot.Halt('')

    ##
    # @if jp
    # @brief 直交操作の座標系がWork0とTool0であることを検証する。
    # @else
    # @brief Perform require Base Frame for this service adapter.
    # @endif
    def _requireBaseFrame(self):
        work = self.robot.Execute('CurWork', self.empty)
        tool = self.robot.Execute('CurTool', self.empty)
        if type(work) is not int or type(tool) is not int or work != 0 or tool != 0:
            raise StateError('Cartesian operations require Work0 and Tool0')

    ##
    # @if jp
    # @brief 現在の直交姿勢をSI単位の姿勢オブジェクトで取得する。
    # @return SI単位の直交姿勢。
    # @else
    # @brief Perform cartesian for this service adapter.
    # @endif
    def cartesian(self):
        self._requireBaseFrame()
        try:
            return fromRC8Transform(list(self.robot.Execute('CurTrn', self.empty)))
        except ValueError as exc:
            raise StateError('Invalid CurTrn feedback: ' + str(exc)) from exc

    ##
    # @if jp
    # @brief 指定した直交姿勢へPTP移動または直線移動する。
    # @param pose 直交姿勢の行列と姿勢フラグ。
    # @param linear 直線移動または直交速度を使用する場合は真。
    # @else
    # @brief Perform move Cartesian for this service adapter.
    # @endif
    def moveCartesian(self, pose, linear):
        self._requireBaseFrame()
        self.robot.Move(2 if linear else 1, cartesianCommand(pose), 'Next')

    ##
    # @if jp
    # @brief 現在の関節角に相対変位を加えて移動する。
    # @param delta バックエンドへ渡す6軸の相対関節角（deg）。
    # @else
    # @brief Perform move Relative for this service adapter.
    # @endif
    def moveRelative(self, delta):
        args = self.variant(self.com.VT_ARRAY | self.com.VT_VARIANT,
                            [relativeJointCommand(delta), 'Next'])
        self.robot.Execute('DriveEx', args)

    ##
    # @if jp
    # @brief 直交動作の速度比を設定する。
    # @param ratio 速度比（%）。
    # @else
    # @brief Perform speed Cartesian for this service adapter.
    # @endif
    def speedCartesian(self, ratio):
        self.robot.Speed(-1, float(ratio))
