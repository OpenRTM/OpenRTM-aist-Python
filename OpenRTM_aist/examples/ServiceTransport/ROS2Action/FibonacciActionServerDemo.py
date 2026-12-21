##
# @file FibonacciActionServerDemo.py
# @brief RTCのFibonacci実装をROS2クライアントへ公開するサンプル。
#
"""Expose an RTC Fibonacci implementation to external ROS2 action clients."""
import argparse
import time
import RTC
import OpenRTM_aist as rtm
from FibonacciActionServer import FibonacciActionServer
from ROS2FibonacciActionServerTransport import ROS2FibonacciActionServerTransportInit


##
# @if jp
# @brief 引数を読み取りサンプルの接続・実行・終了処理を行う
# @else
# @brief Configure, run and clean up the demonstration.
# @endif
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint', default='/fibonacci')
    parser.add_argument('--duration', type=float, default=60)
    args = parser.parse_args()
    manager = rtm.Manager.init(['action-server', '-o', 'naming.enable:NO',
                                '-o', 'logger.enable:NO', '-o', 'manager.shutdown_auto:NO'])
    manager.activateManager()
    manager.getPOA()._get_the_POAManager().activate()
    ROS2FibonacciActionServerTransportInit(manager)
    service = FibonacciActionServer()
    port = rtm.CorbaPort('fibonacci_server')
    port.registerProvider('commands', 'ROS2ActionInterop::FibonacciServerCommands', service)
    port.registerConsumer('notifications', 'ROS2ActionInterop::FibonacciNotifications', service.notifications)
    props = rtm.Properties()
    for key, value in [('interface_type', 'ros2_action_server'), ('endpoint', args.endpoint),
                       ('action_pair', 'fibonacci-server-demo')]:
        props.setProperty('service.' + key, value)
    values = []
    rtm.NVUtil.copyFromProperties(values, props)
    try:
        port.activateInterfaces()
        code, _ = port.connect(RTC.ConnectorProfile('server', '', [], values))
        if code != RTC.RTC_OK:
            raise RuntimeError('Action server connection failed')
        print('Serving ' + args.endpoint, flush=True)
        time.sleep(args.duration)
    finally:
        service.stop()
        port.disconnect_all()
        port.deactivateInterfaces()
        manager.shutdown()


if __name__ == '__main__':
    main()
