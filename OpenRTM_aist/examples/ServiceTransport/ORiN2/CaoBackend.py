"""Optional pywin32 CAO backend. All methods run on CobottaSession's worker."""

import sys
import uuid

from OrinPose import cartesianCommand, fromRC8Transform, relativeJointCommand
from CobottaSession import StateError


class CaoBackend:
    @classmethod
    def prepare(cls):
        if sys.platform != 'win32':
            raise RuntimeError('CAO backend requires Windows')
        # pythoncom's first import initializes its importing thread as STA by
        # default. Load it before creating our MTA worker; no CAO objects here.
        import pythoncom
        from win32com.client import DispatchEx, VARIANT
        return lambda: cls(pythoncom, DispatchEx, VARIANT)

    def __init__(self, com, dispatch, variant):
        self.com, self.dispatch, self.variant = com, dispatch, variant
        self.engine = self.workspace = self.controller = self.robot = None
        self.initialized = self.authority = self.motor = False
        self.controller_name = ''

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

    def _integers(self, values):
        return self.variant(self.com.VT_ARRAY | self.com.VT_I4, values)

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

    def servo(self, on):
        if on and not self.authority:
            self.robot.Execute('TakeArm', self._integers([0, 1]))
            self.authority = True
        self.robot.Execute('Motor', self._integers([1 if on else 0, 0]))
        self.motor = on

    def joints(self):
        values = list(self.robot.Execute('CurJnt', self.empty))
        if len(values) < 6:
            raise RuntimeError('CurJnt has fewer than six axes')
        return values[:6]

    def move(self, degrees):
        pose = '@0 J(' + ','.join(format(v, '.17g') for v in degrees) + ')'
        self.robot.Move(1, pose, 'Next')

    def speed(self, ratio):
        self.robot.Speed(0, self.variant(self.com.VT_R4, float(ratio)))

    def halt(self):
        self.robot.Halt('')

    def _requireBaseFrame(self):
        work = self.robot.Execute('CurWork', self.empty)
        tool = self.robot.Execute('CurTool', self.empty)
        if type(work) is not int or type(tool) is not int or work != 0 or tool != 0:
            raise StateError('Cartesian operations require Work0 and Tool0')

    def cartesian(self):
        self._requireBaseFrame()
        try:
            return fromRC8Transform(list(self.robot.Execute('CurTrn', self.empty)))
        except ValueError as exc:
            raise StateError('Invalid CurTrn feedback: ' + str(exc)) from exc

    def moveCartesian(self, pose, linear):
        self._requireBaseFrame()
        self.robot.Move(2 if linear else 1, cartesianCommand(pose), 'Next')

    def moveRelative(self, delta):
        args = self.variant(self.com.VT_ARRAY | self.com.VT_VARIANT,
                            [relativeJointCommand(delta), 'Next'])
        self.robot.Execute('DriveEx', args)

    def speedCartesian(self, ratio):
        self.robot.Speed(-1, self.variant(self.com.VT_R4, float(ratio)))
