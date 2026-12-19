"""RTC Commands Consumer / Notifications Provider connected to a ROS2 action server."""

import argparse
import threading
import time
import uuid

import RotateAbsoluteAction_idl  # noqa: F401
import ROS2ActionInterop
import ROS2ActionInterop__POA
import OpenRTM_aist as rtm
import RTC
from ROS2RotateAbsoluteActionTransport import ROS2RotateAbsoluteActionTransportInit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint', default='/turtle1/rotate_absolute')
    parser.add_argument('--theta', type=float, default=1.57)
    parser.add_argument('--cancel-after', type=float)
    parser.add_argument('--wait', type=float, default=60)
    args = parser.parse_args()
    changed = threading.Condition()
    results = {}

    class Notifications(ROS2ActionInterop__POA.RotateNotifications):
        def feedback(self, goal_id, values):
            print('feedback:', goal_id, values, flush=True)

        def result(self, goal_id, status, values):
            print('result:', goal_id, status, values, flush=True)
            with changed:
                results[goal_id] = status
                changed.notify_all()

    manager = rtm.Manager.init(['action-demo', '-o', 'naming.enable:NO',
                                '-o', 'logger.enable:NO', '-o', 'manager.shutdown_auto:NO'])
    manager.activateManager()
    manager.getPOA()._get_the_POAManager().activate()
    ROS2RotateAbsoluteActionTransportInit(manager)
    port = rtm.CorbaPort('fibonacci')
    commands = rtm.CorbaConsumer(ROS2ActionInterop.RotateCommands)
    notifications = Notifications()
    port.registerConsumer('commands', 'ROS2ActionInterop::RotateCommands', commands)
    port.registerProvider('notifications', 'ROS2ActionInterop::RotateNotifications', notifications)
    properties = rtm.Properties()
    properties.setProperty('service.interface_type', 'ros2_action')
    properties.setProperty('service.endpoint', args.endpoint)
    properties.setProperty('service.action_pair', uuid.uuid4().hex)
    values = []
    rtm.NVUtil.copyFromProperties(values, properties)
    try:
        port.activateInterfaces()
        code, _ = port.connect(RTC.ConnectorProfile('action', '', [], values))
        if code != RTC.RTC_OK:
            raise RuntimeError('Action connection failed: ' + str(code))
        goal_id = commands._ptr(True).rotate(args.theta)
        print('accepted:', goal_id, flush=True)
        if args.cancel_after is not None:
            time.sleep(args.cancel_after)
            print('cancel accepted:', commands._ptr(True).cancel(goal_id), flush=True)
        with changed:
            if not changed.wait_for(lambda: goal_id in results, args.wait):
                raise TimeoutError('No action result received')
    finally:
        port.disconnect_all()
        port.deactivateInterfaces()
        manager.shutdown()


if __name__ == '__main__':
    main()
