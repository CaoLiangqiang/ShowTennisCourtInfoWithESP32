# ESP32 Arduino 入门教程

[官方原页](https://docs.waveshare.net/ESP32-Arduino-Tutorials/) · 本地归档于 2026-12-05 · [补充教程索引](README.md)

本系列教程将基于微雪 [ESP32-S3-Zero 迷你开发板](https://www.waveshare.net/shop/ESP32-S3-Zero.htm)与 Arduino IDE 环境，旨在帮助学习者入门 ESP32 开发。建议按顺序学习，也可以根据自身需求选择感兴趣的章节学习。

> **信息**
>
> **本教程同时提供视频版本：[哔哩哔哩 - 微雪 ESP32 Arduino 入门教程](https://space.bilibili.com/477406871/lists/6449249)**

> **重要提示：关于开发板的兼容性**
>
> 本教程的核心逻辑适用于所有 ESP32 开发板，但所有硬件操作的示例代码均基于 [ESP32-S3-Zero 迷你开发板](https://www.waveshare.net/shop/ESP32-S3-Zero.htm) 编写。为了确保学习体验的一致性，建议使用基于 **ESP32-S3** 芯片的开发板。
>
> 如果您使用其他型号的 ESP32 开发板，请务必注意：
>
> - **引脚定义不同**：不同开发板的引脚编号和功能布局会有差异。
> - **板载资源不同**：例如，您的开发板可能使用不同引脚的 LED，或者没有板载 RGB LED。
>
> **在运行任何与硬件交互的示例前，请务必对照您手中开发板的引脚图，检查并修改代码中的引脚号，以确保程序正常运行。**

您可以使用手头已有的任意 ESP32 开发板，搭配自行准备的组件来跟随学习。

如果您想省去挑选配件的麻烦，我们也提供以下学习套件，里面包含了学习本系列教程所需的核心硬件：

- [**ESP32-XX-Basic-Kit-Acce**](https://www.waveshare.net/shop/ESP32-XX-Basic-Kit-Acce.htm)：自行准备开发板，搭配该套件学习。
- [**ESP32-S3-Zero Basic Kit**](https://www.waveshare.net/shop/ESP32-S3-Zero-Basic-Kit.htm)：直接跟随本教程学习即可。
- [**ESP32-C3-Zero Basic Kit**](https://www.waveshare.net/shop/ESP32-C3-Zero-Basic-Kit.htm)：需要调整接线。示例程序和接线图：[ESP32-C3-Zero-Basic-Kit-main.zip](https://gitee.com/waveshare/esp32-c3-zero-basic-kit/repository/archive/main.zip) ([GitHub](https://github.com/waveshareteam/ESP32-C3-Zero-Basic-Kit))
- [**ESP32-C6-Zero Basic Kit**](https://www.waveshare.net/shop/ESP32-C6-Zero-Basic-Kit.htm)：需要调整接线。示例程序和接线图：[ESP32-C6-Zero-Basic-Kit-main.zip](https://gitee.com/waveshare/esp32-c6-zero-basic-kit/repository/archive/main.zip) ([GitHub](https://github.com/waveshareteam/ESP32-C6-Zero-Basic-Kit))

---

- [第0节 认识 ESP32](Getting-To-Know-Esp32.md)
- [第1节 安装和配置 Arduino IDE](Arduino-IDE-Setup.md)
- [第2节 Arduino 基础知识](Arduino-Basics.md)
- [第3节 数字输出/输入](Digital-IO.md)
- [第4节 模拟输入](Analog-Input.md)
- [第5节 脉冲宽度调制 (PWM)](PWM.md)
- [第6节 串行通信 (UART)](UART-Communication.md)
- [第7节 I2C 通信](I2C-Communication.md)
- [第8节 SPI 通信](SPI-Communication.md)
- [第9节 Wi-Fi 基础用法](WiFi-Networking-Basic.md)
- [第10节 网页服务器](Web-Server.md)
- [第11节 蓝牙 (Bluetooth)](Bluetooth-Communication.md)
- [第12节 LVGL 图形界面开发](LVGL.md)
- [第13节 综合项目](Fun-Project.md)
  - [交通灯](https://docs.waveshare.net/ESP32-Arduino-Tutorials/13-1-Traffic-Light/)
  - [SOS](https://docs.waveshare.net/ESP32-Arduino-Tutorials/13-2-SOS/)
  - [人体感应灯](https://docs.waveshare.net/ESP32-Arduino-Tutorials/13-3-Presence-Light/)
  - [趣味灯条](https://docs.waveshare.net/ESP32-Arduino-Tutorials/13-4-LED-Strip/)
  - [交互式进度条](https://docs.waveshare.net/ESP32-Arduino-Tutorials/13-5-Progress-Bar/)
  - [网络天气显示](https://docs.waveshare.net/ESP32-Arduino-Tutorials/13-6-Weather-Display/)
