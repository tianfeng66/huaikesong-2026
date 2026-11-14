#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Float32
import numpy as np

class ApiDualArmJointNode(Node):
    def __init__(self):
        super().__init__('api_dual_arm_joint_test')
  
        # Publishers
        self.left_joint_cmd_pub = self.create_publisher(JointState, '/api/left_arm/joint_cmd', 10)
        self.right_joint_cmd_pub = self.create_publisher(JointState, '/api/right_arm/joint_cmd', 10)
  
        # Enable signal
        self.enable_pub = self.create_publisher(Float32, '/api/fsm/enable', 10)
  
        # Subscribers
        self.create_subscription(
            JointState,
            "/left_arm/joint_states",
            self.left_joint_state_callback,
            10
        )
        self.create_subscription(
            JointState,
            "/right_arm/joint_states",
            self.right_joint_state_callback,
            10
        )
  
        self.current_left_joint_state = None
        self.current_right_joint_state = None
  
        # Target values
        # Left: [0, 1.57, 0, 0.26, 0, 0, 0]
        # Right: [0, -1.57, 0, -0.26, 0, 0, 0] (Symmetric)
        self.target_left_position = np.array([0, 1.57, 0, 0.26, 0, 0, 0])
        self.target_right_position = np.array([0, -1.57, 0, -0.26, 0, 0, 0])
  
        # Timers
        self.create_timer(0.05, self.enable_callback)
        self.create_timer(0.02, self.timer_callback)
  
        self.get_logger().info("API Dual Arm Joint Test Node Started")

    def enable_callback(self):
        msg = Float32()
        msg.data = 1.0
        self.enable_pub.publish(msg)

    def left_joint_state_callback(self, msg):
        self.current_left_joint_state = msg

    def right_joint_state_callback(self, msg):
        self.current_right_joint_state = msg

    def timer_callback(self):
        # Process Left Arm
        if self.current_left_joint_state is not None:
            self._process_arm(
                self.current_left_joint_state, 
                self.target_left_position, 
                self.left_joint_cmd_pub, 
                "Left"
            )
        else:
            self.get_logger().warning("Waiting for left joint states...", throttle_duration_sec=1.0)

        # Process Right Arm
        if self.current_right_joint_state is not None:
            self._process_arm(
                self.current_right_joint_state, 
                self.target_right_position, 
                self.right_joint_cmd_pub, 
                "Right"
            )
        else:
            self.get_logger().warning("Waiting for right joint states...", throttle_duration_sec=1.0)

    def _process_arm(self, current_state, target_pos, pub, arm_name):
        current_pos = np.array(current_state.position)
  
        if len(current_pos) != len(target_pos):
            self.get_logger().warning(f"{arm_name} dimension mismatch: {len(current_pos)} vs {len(target_pos)}", throttle_duration_sec=1.0)
            return
  
        # position = 期望关节角；velocity 由平台自动计算，这里留 0。
        msg = JointState()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.name = current_state.name
        msg.position = target_pos.tolist()
        msg.velocity = [0.0] * len(target_pos)
        msg.effort = [0.0] * len(target_pos)
  
        pub.publish(msg)

def main(args=None):
    rclpy.init(args=args)
    node = ApiDualArmJointNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()