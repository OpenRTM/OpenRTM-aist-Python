##
# @file FibonacciActionServer.py
# @brief Fibonacciを非同期計算するRTC側のサンプル実装。
#
"""RTC-side asynchronous Fibonacci server; orders 6/7 demonstrate abort/reject."""
import threading

from omniORB import CORBA
import FibonacciAction_idl  # noqa: F401
import ROS2ActionInterop
import ROS2ActionInterop__POA
import OpenRTM_aist as rtm


##
# @if jp
# @class FibonacciActionServer
# @brief RTC上でFibonacciを非同期実行するサンプルサービス
# @else
# @brief Execute Fibonacci goals asynchronously inside an RTC.
# @endif
class FibonacciActionServer(ROS2ActionInterop__POA.FibonacciServerCommands):
    ##
    # @if jp
    # @brief 状態と通信資源の所有情報を初期化する
    # @else
    # @brief Initialize the instance state and resource ownership.
    # @endif
    def __init__(self):
        self.notifications = rtm.CorbaConsumer(ROS2ActionInterop.FibonacciNotifications)
        self.canceled = threading.Event()
        self.worker = None
        self.goal_id = None

    ##
    # @if jp
    # @brief ゴールの受理を判断し非同期計算を開始する
    # @param goal_id 対応するゴールのUUID文字列
    # @param order Fibonacci列の要求次数（1～46）
    # @return ゴールを受理した場合は真。
    # @else
    # @brief Accept a valid goal and start asynchronous RTC computation.
    # @endif
    def accept(self, goal_id, order):
        if not 1 <= order <= 46 or order == 7:
            return False
        if self.worker is not None:
            self.worker.join()
        self.goal_id = goal_id
        self.canceled.clear()
        target = self.notifications._ptr(True)

        ##
        # @if jp
        # @brief Fibonacci列を計算し途中経過と終了状態を通知する
        # @else
        # @brief Compute Fibonacci asynchronously and send feedback and a result.
        # @endif
        def calculate():
            values = [0, 1]
            try:
                for _ in range(1, order):
                    if self.canceled.is_set():
                        target.result(goal_id, 5, values)
                        return
                    values.append(values[-1] + values[-2])
                    target.feedback(goal_id, values)
                    self.canceled.wait(.05)
                target.result(goal_id, 6 if order == 6 else 4, values)
            except (CORBA.BAD_INV_ORDER, CORBA.OBJECT_NOT_EXIST):
                pass

        self.worker = threading.Thread(target=calculate, daemon=True)
        self.worker.start()
        return True

    ##
    # @if jp
    # @brief 指定されたゴールのキャンセルを要求または判断する
    # @param goal_id 対応するゴールのUUID文字列
    # @return 指定ゴールのキャンセルを受け付けた場合は真。
    # @else
    # @brief Request or decide cancellation of the identified goal.
    # @endif
    def cancel(self, goal_id):
        if goal_id != self.goal_id:
            return False
        self.canceled.set()
        return True

    ##
    # @if jp
    # @brief 新規受付を停止して処理中の呼び出しと所有ワーカーの終了を待つ
    # @else
    # @brief Stop admission and wait for active calls and workers.
    # @endif
    def stop(self):
        self.canceled.set()
        if self.worker is not None:
            self.worker.join()
