"""RTC-side asynchronous Fibonacci server; orders 6/7 demonstrate abort/reject."""
import threading

from omniORB import CORBA
import FibonacciAction_idl  # noqa: F401
import ROS2ActionInterop
import ROS2ActionInterop__POA
import OpenRTM_aist as rtm


class FibonacciActionServer(ROS2ActionInterop__POA.FibonacciServerCommands):
    def __init__(self):
        self.notifications = rtm.CorbaConsumer(ROS2ActionInterop.FibonacciNotifications)
        self.canceled = threading.Event()
        self.worker = None
        self.goal_id = None

    def accept(self, goal_id, order):
        if not 1 <= order <= 46 or order == 7:
            return False
        if self.worker is not None:
            self.worker.join()
        self.goal_id = goal_id
        self.canceled.clear()
        target = self.notifications._ptr(True)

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

    def cancel(self, goal_id):
        if goal_id != self.goal_id:
            return False
        self.canceled.set()
        return True

    def stop(self):
        self.canceled.set()
        if self.worker is not None:
            self.worker.join()
