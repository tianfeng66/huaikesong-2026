#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32MultiArray

class ChassisVelocityPublisher(Node):
    """
    底盘速度命令发布节点，持续运行约 2 秒后发送零速度并退出。
    """

    def __init__(self):
        super().__init__('chassis_velocity_api_publisher')

        self.chassis_vel_pub = self.create_publisher(
            Float32MultiArray,
            '/api/chassis/velocity',
            10
        )

        # 发布频率 10Hz
        self.publish_rate = 10.0
        self.timer = self.create_timer(1.0 / self.publish_rate, self.publish_velocity_cmd)

        # 速度命令（初始为 0）
        self.linear_x = 0.0
        self.linear_y = 0.0
        self.wz = 0.0

        # 2秒后自动停止的定时器
        self.shutdown_timer = self.create_timer(2.0, self.shutdown_callback)

        self.get_logger().info('Chassis velocity publisher started (will run for 2 seconds)')


    def publish_velocity_cmd(self):
        """定时发布速度命令"""
        msg = Float32MultiArray()
        msg.data = [self.linear_x, self.linear_y, self.wz]
        self.chassis_vel_pub.publish(msg)
        self.get_logger().info(
            f'Published: linear_x={self.linear_x:.2f}, '
            f'linear_y={self.linear_y:.2f}, wz={self.wz:.2f}'
        )

    def shutdown_callback(self):
        """2秒后停止：发布零速度并关闭节点"""
        self.get_logger().info('Test finished, stopping robot.')

        # 发布零速度确保停止
        stop_msg = Float32MultiArray()
        stop_msg.data = [0.0, 0.0, 0.0]
        self.chassis_vel_pub.publish(stop_msg)

        # 取消所有定时器
        self.timer.cancel()
        self.shutdown_timer.cancel()

        # 设置标志，让主循环退出
        self.shutdown_flag = True

    def set_velocity(self, linear_x, linear_y, wz):
        """设置底盘线速度（m/s）和角速度（rad/s）"""
        self.linear_x = linear_x
        self.linear_y = linear_y
        self.wz = wz


def main(args=None):
    rclpy.init(args=args)

    # 创建节点
    chassis_publisher = ChassisVelocityPublisher()

    # 设置微小直线速度（沿 x 轴正方向 0.05 m/s）
    chassis_publisher.set_velocity(
        linear_x=0.05,
        linear_y=0.0,
        wz=0.0
    )

    # 自定义主循环，检测退出标志
    try:
        while rclpy.ok() and not hasattr(chassis_publisher, 'shutdown_flag'):
            rclpy.spin_once(chassis_publisher, timeout_sec=0.1)
    except KeyboardInterrupt:
        chassis_publisher.get_logger().info('Interrupted by user')
    finally:
        # 确保最后发布零速度
        stop_msg = Float32MultiArray()
        stop_msg.data = [0.0, 0.0, 0.0]
        chassis_publisher.chassis_vel_pub.publish(stop_msg)

        chassis_publisher.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()