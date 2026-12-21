##
# @file RotateAbsoluteActionDemo.py
# @brief RTCからturtlesimのRotateAbsoluteを呼び出すサンプル。
#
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


##
# @if jp
# @brief 引数を読み取りサンプルの接続・実行・終了処理を行う
# @else
# @brief Configure, run and clean up the demonstration.
# @endif
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint', default='/turtle1/rotate_absolute')
    parser.add_argument('--theta', type=float, default=1.57)
    parser.add_argument('--cancel-after', type=float)
    parser.add_argument('--wait', type=float, default=60)
    args = parser.parse_args()
    changed = threading.Condition()
    results = {}

    ##
    # @if jp
    # @class Notifications
    # @brief 型付きのアクション通知を受け渡すServant
    # @else
    # @brief Implement the typed action notification interface.
    # @endif
    class Notifications(ROS2ActionInterop__POA.RotateNotifications):
        ##
        # @if jp
        # @brief ゴールに対応する途中経過を通知する
        # @param goal_id 対応するゴールのUUID文字列
        # @param values 通知するFibonacci整数列
        # @else
        # @brief Deliver feedback for the identified goal.
        # @endif
        def feedback(self, goal_id, values):
            print('feedback:', goal_id, values, flush=True)

        ##
        # @if jp
        # @brief ゴールの終了状態と計算結果を通知する
        # @param goal_id 対応するゴールのUUID文字列
        # @param status ROS2ゴール状態（最終結果は4・5・6）
        # @param values 通知するFibonacci整数列
        # @else
        # @brief Deliver the terminal status and result for the identified goal.
        # @endif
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
