#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Float32
import numpy as np

TARGETS = {
    "right_arm": np.array([-0.50, -0.92, 0.52, -1.28, 0.32, 0.55, -0.52]),
    "left_arm": np.array([0.41, 1.16, -0.47, 0.90, 0.23, -0.15, 0.60]),
}

class InitialPositionNode(Node):
    def __init__(self):
        super().__init__("initial_position_demo")
        self.joint_publishers = {
            side: self.create_publisher(JointState, f"/api/{side}/joint_cmd", 10)
            for side in TARGETS
        }
        self.enable_pub = self.create_publisher(Float32, "/api/fsm/enable", 10)

        self.current = {side: None for side in TARGETS}
        self.start = {side: None for side in TARGETS}
        self.names = {side: [] for side in TARGETS}
        for side in TARGETS:
            self.create_subscription(
                JointState,
                f"/{side}/joint_states",
                lambda msg, arm=side: self.state_callback(arm, msg),
                10,
            )

        self.start_time = None
        self.converged_since = None
        self.finished = False
        self.duration = 5.0
        self.tolerance = 0.05
        self.create_timer(0.05, self.publish_enable)  # 20 Hz
        self.create_timer(0.01, self.publish_trajectory)  # 100 Hz

    def state_callback(self, side, msg):
        if len(msg.position) != 7:
            return
        position = np.array(msg.position, dtype=float)
        self.current[side] = position
        self.names[side] = list(msg.name)
        if self.start[side] is None:
            self.start[side] = position.copy()

    def publish_enable(self):
        if not self.finished:
            self.enable_pub.publish(Float32(data=1.0))

    def publish_trajectory(self):
        if self.finished or any(self.start[side] is None for side in TARGETS):
            return

        now = self.get_clock().now()
        if self.start_time is None:
            self.start_time = now
            self.get_logger().info("Initial joint states latched; starting interpolation")

        elapsed = (now - self.start_time).nanoseconds / 1e9
        alpha = min(elapsed / self.duration, 1.0)

        for side, target in TARGETS.items():
            command = self.start[side] * (1.0 - alpha) + target * alpha
            msg = JointState()
            msg.header.stamp = now.to_msg()
            msg.name = self.names[side]
            msg.position = command.tolist()
            msg.velocity = [0.0] * 7
            msg.effort = [0.0] * 7
            self.joint_publishers[side].publish(msg)

        if alpha < 1.0:
            return

        max_error = max(
            np.max(np.abs(self.current[side] - target))
            for side, target in TARGETS.items()
        )
        if max_error < self.tolerance:
            if self.converged_since is None:
                self.converged_since = now
            elif (now - self.converged_since).nanoseconds / 1e9 >= 0.5:
                self.finished = True
                self.get_logger().info("Both arms converged!")
        else:
            self.converged_since = None

    def disable(self):
        self.enable_pub.publish(Float32(data=0.0))

def main(args=None):
    rclpy.init(args=args)
    node = InitialPositionNode()
    try:
        while rclpy.ok() and not node.finished:
            rclpy.spin_once(node, timeout_sec=0.1)
    except KeyboardInterrupt:
        pass
    finally:
        node.disable()
        node.destroy_node()
        rclpy.shutdown()

if __name__ == "__main__":
    main()