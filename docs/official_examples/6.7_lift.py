#!/usr/bin/env python3
import time
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32MultiArray

class LiftServoApiDemo(Node):
    def __init__(self):
        super().__init__("lift_servo_api_demo")
        self.servo_command_pub = self.create_publisher(
            Float32MultiArray,
            "/api/servo/cmd",
            10,
        )

    def publish_servo_command(self, normalized_velocity: float, servo_enabled: bool):
        normalized_velocity = max(-1.0, min(1.0, float(normalized_velocity)))
        if not servo_enabled:
            normalized_velocity = 0.0
        msg = Float32MultiArray()
        msg.data = [
            normalized_velocity,          # 归一化速度指令 [-1, 1]
            1.0 if servo_enabled else 0.0, # 使能标志
        ]
        self.servo_command_pub.publish(msg)

    def publish_for_duration(
        self,
        normalized_velocity: float,
        servo_enabled: bool,
        duration_sec: float,
        rate_hz: float = 20.0,
    ):
        dt = 1.0 / rate_hz
        end_time = time.time() + duration_sec
        while rclpy.ok() and time.time() < end_time:
            self.publish_servo_command(normalized_velocity, servo_enabled)
            rclpy.spin_once(self, timeout_sec=0.0)
            time.sleep(dt)

    def stop_and_disable(self):
        self.publish_servo_command(0.0, False)

    def run_demo(self):
        self.get_logger().info("Lift up")
        self.publish_for_duration(
            normalized_velocity=0.30,
            servo_enabled=True,
            duration_sec=1.5,
        )
        self.get_logger().info("Pause")
        self.publish_for_duration(
            normalized_velocity=0.0,
            servo_enabled=True,
            duration_sec=0.4,
        )
        self.get_logger().info("Lift down")
        self.publish_for_duration(
            normalized_velocity=-0.30,
            servo_enabled=True,
            duration_sec=1.5,
        )
        self.get_logger().info("Stop")
        self.stop_and_disable()

def main(args=None):
    rclpy.init(args=args)
    node = LiftServoApiDemo()
    try:
        node.run_demo()
    except KeyboardInterrupt:
        pass
    finally:
        node.stop_and_disable()
        node.destroy_node()
        rclpy.shutdown()

if __name__ == "__main__":
    main()