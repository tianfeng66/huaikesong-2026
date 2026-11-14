#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32
from geometry_msgs.msg import Pose

GRIPPER_CMD = 0.0      # 最大张开方向前馈力矩；1.0 为最大合爪方向，均不是位置
ENABLE_FSM = True      # True：本示例持续发布 FSM 心跳；False：仅停止本示例的心跳发布

class ApiDualGripperEEHoldNode(Node):
    def __init__(self):
        super().__init__('api_dual_gripper_ee_hold_test')

        # Gripper Publishers
        self.left_gripper_pub = self.create_publisher(Float32, '/api/left_gripper/cmd', 10)
        self.right_gripper_pub = self.create_publisher(Float32, '/api/right_gripper/cmd', 10)

        # Target pose Publishers (subscribed by mux in cartesian mode)
        self.left_pose_pub = self.create_publisher(Pose, '/api/left_arm/target_pose', 10)
        self.right_pose_pub = self.create_publisher(Pose, '/api/right_arm/target_pose', 10)

        # FSM enable
        self.enable_pub = self.create_publisher(Float32, '/api/fsm/enable', 10)

        # Subscribe to current EE pose (FK output)
        self.create_subscription(
            Pose,
            "/left_arm/current_ee_pose",
            self.left_pose_callback,
            10
        )
        self.create_subscription(
            Pose,
            "/right_arm/current_ee_pose",
            self.right_pose_callback,
            10
        )
        self.current_left_pose = None
        self.current_right_pose = None

        # Timers
        self.create_timer(0.02, self.timer_callback)  # 50 Hz 控制流
        self.create_timer(0.05, self.enable_callback)  # 20 Hz FSM 心跳

        self.get_logger().info("API Dual Gripper EE-Hold Test Node Started")

    def left_pose_callback(self, msg):
        # Latch only the first frame (snapshot) to avoid a current->target feedback loop
        if self.current_left_pose is None:
            self.current_left_pose = msg

    def right_pose_callback(self, msg):
        if self.current_right_pose is None:
            self.current_right_pose = msg

    def enable_callback(self):
        if not ENABLE_FSM:
            return
        enable_msg = Float32()
        enable_msg.data = 1.0
        self.enable_pub.publish(enable_msg)

    def timer_callback(self):
        if self.current_left_pose is None or self.current_right_pose is None:
            self.get_logger().warn("Waiting for current_ee_pose data...")
            return

        # Publish Gripper Command
        gripper_msg = Float32()
        gripper_msg.data = GRIPPER_CMD

        # 持续回发锁存位姿，使手臂控制流保持有效
        self.left_pose_pub.publish(self.current_left_pose)
        self.right_pose_pub.publish(self.current_right_pose)

        # Publish gripper command
        self.left_gripper_pub.publish(gripper_msg)
        self.right_gripper_pub.publish(gripper_msg)

def main(args=None):
    rclpy.init(args=args)
    node = ApiDualGripperEEHoldNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if ENABLE_FSM:
            disable_msg = Float32()
            disable_msg.data = 0.0
            node.enable_pub.publish(disable_msg)
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()