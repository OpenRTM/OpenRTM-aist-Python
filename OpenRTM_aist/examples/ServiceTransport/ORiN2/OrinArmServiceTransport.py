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


def _result(code, message=''):
    return JARA_ARM.RETURN_ID(code, message)


class _ServantState:
    def __init__(self, session):
        self.session = session
        self.lock = threading.RLock()

    def detach(self):
        with self.lock:
            session, self.session = self.session, None
        if session is not None:
            session.release()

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


class CommonServant(_ServantState, JARA_ARM__POA.ManipulatorCommonInterface_Common):
    def servoON(self):
        return self.perform(lambda: self.session.servo(True))

    def servoOFF(self):
        return self.perform(lambda: self.session.servo(False))

    def getFeedbackPosJoint(self):
        return self.perform(lambda: self.session.joints(), [])


class MiddleServant(_ServantState, JARA_ARM__POA.ManipulatorCommonInterface_Middle):
    def stop(self):
        return self.perform(lambda: self.session.halt())

    def setSpeedJoint(self, ratio):
        return self.perform(lambda: self.session.speed(ratio))

    def setSpeedCartesian(self, ratio):
        return self.perform(lambda: self.session.speedCartesian(ratio))

    def movePTPJointAbs(self, joints):
        return self.perform(lambda: self.session.move(joints))

    def movePTPJointRel(self, joints):
        return self.perform(lambda: self.session.moveRelative(joints))

    def _moveCartesian(self, pose, linear):
        return self.perform(lambda: self.session.moveCartesian(
            CartesianPose([list(row) for row in pose.carPos], pose.structFlag), linear))

    def movePTPCartesianAbs(self, pose):
        return self._moveCartesian(pose, False)

    def moveLinearCartesianAbs(self, pose):
        return self._moveCartesian(pose, True)

    def getFeedbackPosCartesian(self):
        def operation():
            pose = self.session.cartesian()
            return JARA_ARM.CarPosWithElbow(pose.matrix, 0., pose.figure)
        return self.perform(operation, JARA_ARM.CarPosWithElbow([[0.] * 4 for _ in range(3)], 0., 0))

    def setHome(self, joints):
        return self.perform(lambda: self.session.setHome(joints))

    def getHome(self):
        return self.perform(lambda: self.session.home(), [])

    def goHome(self):
        return self.perform(lambda: self.session.goHome())


def _unsupported(name, outputs=None):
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


class _Provider(rtm.ServiceProviderBase):
    def __init__(self, servant_type):
        super().__init__()
        self.servant_type = servant_type

    def __del__(self):
        self.shutdown()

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

    def shutdown(self):
        servant = self.getServant()
        self.deactivateServant()
        if servant is not None:
            servant.detach()
        super().shutdown()


def OrinArmServiceTransportInit(manager=None):
    factory = rtm.ServiceProviderFactory.instance()
    factory.addFactory('orin2:JARA_ARM::ManipulatorCommonInterface_Common', lambda: _Provider(CommonServant))
    factory.addFactory('orin2:JARA_ARM::ManipulatorCommonInterface_Middle', lambda: _Provider(MiddleServant))
