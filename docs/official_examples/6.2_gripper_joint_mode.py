#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32
from sensor_msgs.msg import JointState

class ApiDualGripperJointNode(Node):
    def __init__(self):
        super().__init__('api_dual_gripper_joint_test')
  
  
        # Gripper Publishers
        self.left_gripper_pub = self.create_publisher(Float32, '/api/left_gripper/cmd', 10)
        self.right_gripper_pub = self.create_publisher(Float32, '/api/right_gripper/cmd', 10)

        self.left_joint_cmd_pub = self.create_publisher(JointState, '/api/left_arm/joint_cmd', 10)
        self.right_joint_cmd_pub = self.create_publisher(JointState, '/api/right_arm/joint_cmd', 10)

        # 持续发布 FSM 心跳和机械臂保持指令，使手臂控制流保持有效。
        # 夹爪指令会随对应手臂控制流下发。
        self.enable_pub = self.create_publisher(Float32, '/api/fsm/enable', 10)
        self.create_timer(0.05, self.enable_callback)  # 20Hz 心跳
  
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
  
        # Timers
        self.create_timer(0.02, self.timer_callback) # 50Hz
  
        self.get_logger().info("API Dual Gripper Joint Test Node Started")

  
    def left_joint_state_callback(self, msg):
        self.current_left_joint_state = msg

    def right_joint_state_callback(self, msg):
        self.current_right_joint_state = msg

    def enable_callback(self):
        msg = Float32()
        msg.data = 1.0
        self.enable_pub.publish(msg)

    def timer_callback(self):
        current_time = self.get_clock().now()
  
        # Publish Gripper Command
        gripper_msg = Float32()
        # 0.04：张开方向前馈力矩输入，不是开合位置
        gripper_msg.data = 0.04
  
        if self.current_left_joint_state is None or self.current_right_joint_state is None:
            self.get_logger().warn("Waiting for joint state data...")
            return
  
        left_joint_cmd = JointState()
        left_joint_cmd.header.stamp = current_time.to_msg()  
        left_joint_cmd.name = self.current_left_joint_state.name
        left_joint_cmd.position = self.current_left_joint_state.position
        left_joint_cmd.velocity = [0.0] * len(self.current_left_joint_state.name)  
        left_joint_cmd.effort = [0.0] * len(self.current_left_joint_state.name)
  
        right_joint_cmd = JointState()
        right_joint_cmd.header.stamp = current_time.to_msg()
        right_joint_cmd.name = self.current_right_joint_state.name
        right_joint_cmd.position = self.current_right_joint_state.position
        right_joint_cmd.velocity = [0.0] * len(self.current_right_joint_state.name)
        right_joint_cmd.effort = [0.0] * len(self.current_right_joint_state.name)
  
        self.left_joint_cmd_pub.publish(left_joint_cmd)
        self.right_joint_cmd_pub.publish(right_joint_cmd)
  
        self.left_gripper_pub.publish(gripper_msg)
        self.right_gripper_pub.publish(gripper_msg)

def main(args=None):
    rclpy.init(args=args)
    node = ApiDualGripperJointNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()