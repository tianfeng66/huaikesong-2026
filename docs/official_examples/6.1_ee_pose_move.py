#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from geometry_msgs.msg import Pose
from std_msgs.msg import Float32, Int32
import numpy as np

FSM_READY = 2

def quaternion_slerp(q0, q1, t, shortest=True):
    q0 = np.array(q0, dtype=np.float64)
    q1 = np.array(q1, dtype=np.float64)

    q0 /= np.linalg.norm(q0)
    q1 /= np.linalg.norm(q1)

    dot = np.dot(q0, q1)
    if shortest and dot < 0.0:
        q1 = -q1
        dot = -dot
    dot = np.clip(dot, -1.0, 1.0)

    if np.abs(dot - 1.0) < 1e-6:
        return q0.tolist()

    theta = np.arccos(dot) * t
    sin_theta = np.sin(np.arccos(dot))
    q_rot = q0 * np.cos(theta) + (q1 - q0 * dot) * np.sin(theta) / sin_theta
    return q_rot.tolist()

class SinglePointMoveNode(Node):
    def __init__(self):
        super().__init__('single_point_move_node')

        # 发布器
        self.left_pose_pub = self.create_publisher(Pose, '/api/left_arm/target_pose', 10)
        self.enable_pub = self.create_publisher(Float32, '/api/fsm/enable', 10)

        # 订阅当前末端位姿
        self.left_pose_sub = self.create_subscription(
            Pose, '/left_arm/current_ee_pose', self.left_pose_callback, 10)
        self.fsm_state_sub = self.create_subscription(
            Int32, '/fsm_state', self.fsm_state_callback, 10)

        self.enable_timer = self.create_timer(0.05, self.enable_callback)
        self.traj_timer = self.create_timer(0.02, self.timer_callback)

        # 目标位姿（用户定义）
        self.target_pose = Pose()
        self.target_pose.position.x = -0.014433992985935767
        self.target_pose.position.y = 0.0181230355198717
        self.target_pose.position.z = -0.545
        self.target_pose.orientation.x = -0.651863775688076
        self.target_pose.orientation.y = 0.260180077341881
        self.target_pose.orientation.z = 0.7053938323707012
        self.target_pose.orientation.w = 0.0989923560353721

        self.current_left = None
        self.fsm_state = None
        self.traj_points = []   
        self.traj_index = 0   
        self.traj_active = False  
        self.plan_done = False  
        self.reached = False   

        self.pos_tolerance = 0.005  
        self.quat_dot_tolerance = 0.99  

    def enable_callback(self):
        msg = Float32()
        msg.data = 1.0
        self.enable_pub.publish(msg)

    def fsm_state_callback(self, msg):
        self.fsm_state = msg.data

    def left_pose_callback(self, msg):
        self.current_left = msg

        if not self.plan_done and self.current_left is not None:
            self.generate_trajectory()
            self.plan_done = True

        if not self.reached and self.current_left is not None:
            self.check_reached()

    def generate_trajectory(self):
        start = self.current_left
        p_start = [start.position.x, start.position.y, start.position.z]
        q_start = [start.orientation.x, start.orientation.y,
                   start.orientation.z, start.orientation.w]

        p_target = [self.target_pose.position.x, self.target_pose.position.y,
                    self.target_pose.position.z]
        q_target = [self.target_pose.orientation.x, self.target_pose.orientation.y,
                    self.target_pose.orientation.z, self.target_pose.orientation.w]

        # 根据直线距离决定插值步数（至少 20 步）
        dist = np.linalg.norm(np.array(p_target) - np.array(p_start))
        steps = max(int(dist / 0.01), 20)

        self.traj_points = []
        for i in range(steps + 1):
            t = i / steps

            px = p_start[0] + (p_target[0] - p_start[0]) * t
            py = p_start[1] + (p_target[1] - p_start[1]) * t
            pz = p_start[2] + (p_target[2] - p_start[2]) * t

            q_interp = quaternion_slerp(q_start, q_target, t)

            pose = Pose()
            pose.position.x = px
            pose.position.y = py
            pose.position.z = pz
            pose.orientation.x = q_interp[0]
            pose.orientation.y = q_interp[1]
            pose.orientation.z = q_interp[2]
            pose.orientation.w = q_interp[3]

            self.traj_points.append(pose)

        self.traj_index = 0
        self.traj_active = True
        self.get_logger().info(f"Trajectory generated with {len(self.traj_points)} points")

    def timer_callback(self):
        if self.fsm_state != FSM_READY or not self.traj_active:
            return

        if self.traj_index < len(self.traj_points):
            self.left_pose_pub.publish(self.traj_points[self.traj_index])
            self.traj_index += 1
        else:
            self.traj_active = False
            self.get_logger().info("All trajectory points published, waiting for actual arrival...")

    def check_reached(self):
        """检查是否已到达目标位姿"""
        dx = self.current_left.position.x - self.target_pose.position.x
        dy = self.current_left.position.y - self.target_pose.position.y
        dz = self.current_left.position.z - self.target_pose.position.z
        pos_err = np.sqrt(dx*dx + dy*dy + dz*dz)

        q_curr = [self.current_left.orientation.x, self.current_left.orientation.y,
                  self.current_left.orientation.z, self.current_left.orientation.w]
        q_tar = [self.target_pose.orientation.x, self.target_pose.orientation.y,
                 self.target_pose.orientation.z, self.target_pose.orientation.w]

        q_curr = np.array(q_curr) / np.linalg.norm(q_curr)
        q_tar = np.array(q_tar) / np.linalg.norm(q_tar)
        dot = abs(np.dot(q_curr, q_tar))

        if pos_err < self.pos_tolerance and dot > self.quat_dot_tolerance:
            self.reached = True
            self.traj_active = False
            # 停止轨迹发布定时器
            self.traj_timer.cancel()
            # 停止 enable 定时器，并发送一次禁用信号
            if hasattr(self, 'enable_timer'):
                self.enable_timer.cancel()
            disable_msg = Float32()
            disable_msg.data = 0.0
            self.enable_pub.publish(disable_msg)
            self.get_logger().info(f"Target reached! Position error = {pos_err:.4f} m, "
                                   f"Quaternion dot = {dot:.4f}. Timer stopped.")

def main(args=None):
    rclpy.init(args=args)
    node = SinglePointMoveNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        disable_msg = Float32()
        disable_msg.data = 0.0
        node.enable_pub.publish(disable_msg)
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()