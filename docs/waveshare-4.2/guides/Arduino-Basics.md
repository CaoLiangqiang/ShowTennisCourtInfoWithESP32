# Arduino 基础知识

[官方原页](https://docs.waveshare.net/ESP32-Arduino-Tutorials/Arduino-Basics/) · 本地归档于 2026-12-05 · [补充教程索引](README.md)

> **重要提示：关于开发板的兼容性**
>
> 本教程的核心逻辑适用于所有 ESP32 开发板，但所有操作步骤均以 [**微雪 ESP32-S3-Zero 迷你开发板**](https://www.waveshare.net/shop/ESP32-S3-Zero.htm) 为例进行讲解。如果您使用其他型号的开发板，请根据实际情况修改相应设置。

[观看官方视频（需联网）](https://www.bilibili.com/video/BV1Nun1zqEM6/)

Arduino 编程语言基于 C/C++，专为 Arduino 及其兼容的微控制器平台设计。它通过一套简单易懂的函数库和核心结构，极大地简化了微控制器的编程，让初学者和专业人士都能轻松地操控硬件。

<a id="first-arduino-program"></a>

## 1. 运行第一个程序

接下来我们将运行一个经典的 "Hello World" 程序。通过将代码上传到 ESP32 开发板，使其通过串口向电脑发送 "Hello World！"。该示例可用于测试开发环境是否正常，并帮助熟悉 Arduino 编程。

> **注意**
>
> 在开始之前，请确保你已经按照 [此教程](Arduino-IDE-Setup.md) 配置好了开发环境。

<a id="11-代码"></a>

### 1.1 代码

打开 Arduino IDE，复制下面的代码。

```cpp
void setup() {
  // 在此处的代码会运行一次：
  Serial.begin(9600);  // 初始化串口通信，设置波特率为 9600
  while (!Serial){
    ; // 等待串口连接建立
  };
  Serial.println("Hello World!");  // 通过串口发送字符串 "Hello World!" 并换行
}

void loop() {
  // 在此处的代码会一直重复运行：
}
```

<a id="12-上传程序到开发板"></a>

### 1.2 上传程序到开发板

<a id="选择开发板和端口"></a>

#### 选择开发板和端口

- 打开开发板和端口选择器：

  ![开发板和端口选择器](images/02-Port-And-Board-1198e9d73b1029512b79054de0f6d748-846b67db15c9.webp)
- **选择端口**：

  通过 USB 数据线将 ESP32 开发板连接到电脑。正常情况下，端口列表中会**新增**一个端口（COMx 或 /dev/cu...），这就是您的开发板。点击选中该端口。

  ![选择端口](images/02-Port-253b160ba7d96152a57e376c84cbfc7b-5fa0c4202053.webp)

  > **端口没有出现？**
  >
  > 如果未能找到新端口，请尝试手动进入下载模式：**按住 “BOOT” 按钮，同时插入 USB 数据线，然后再松开按钮。** 之后再次检查端口列表，应该就能看到端口了。
  >
  > [观看官方演示视频（需联网）](https://docs.waveshare.net/assets/medias/02-DownloadMode-5d105261b35113ceefed396b12062626.mp4)
  >
  > **注**：若通过此方式连接开发板，烧录成功后需要手动按下 reset 按钮或重新插拔 USB 数据线才能运行程序。
- **选择开发板型号**：

  选择所用开发板对应的型号。以微雪 ESP32-S3-Zero 开发板为例，搜索 `esp32 s3 zero`，选中 **Waveshare ESP32-S3-Zero**，最后点击“确定”。

  ![选择开发板](images/02-Board-7c72f5ae65ad8eb645edf862b31c1170-105ee788ae7a.webp)

  > **找不到型号？**
  >
  > 如果所用开发板不在列表中，可选择通用的 “ESP32XX Dev Module”，比如 ESP32S3 Dev Module。

<a id="打开-usb-cdc-on-boot-可选"></a>

#### 打开 USB CDC On Boot （可选）

- 在 **工具** 菜单中，检查 **USB CDC On Boot** 选项。

  > **信息**
  >
  > 部分 ESP32 开发板（如 ESP32-S3 系列）可通过芯片自带的原生 USB 接口进行固件下载或串口通信，无需集成独立的 USB 转串口芯片（如 CH340、CP2102）。
  >
  > 对于这类开发板，需要在 Arduino IDE 中开启 USB CDC On Boot 功能。（[更多信息](https://docs.espressif.com/projects/arduino-esp32/en/latest/tutorials/cdc_dfu_flash.html#usb-cdc)）
  >
  > **以微雪 ESP32-S3-Zero 开发板为例，其依赖于 USB CDC On Boot 功能。该选项通常默认开启，请在 Arduino IDE 的 “工具” 菜单中，检查并确认 “USB CDC On Boot” 选项已设置为 “Enabled”。**

  ![检查 USB CDC On Boot](images/02-USB-CDC-77455089c2cdef66552c8cc49b7957a7-9c698a614181.webp)

<a id="编译并上传代码"></a>

#### 编译并上传代码

- 点击 IDE 左上角的 “上传” 按钮。IDE 会先编译代码，然后将其写入开发板。

  ![UploadCode](images/02-Upload-Code-8265d9799ba9aa482d3e5a20fb8fb652-cdf229ddbf31.webp)

<a id="13-查看代码效果"></a>

### 1.3 查看代码效果

- 代码上传成功后，打开串口监视器。

  ![Open-Serial-Monitor](images/02-Open-Serial-Monitor-930a14aaa77d640ca0492d25185044c2-cf180eaa1a5e.webp)
- 确保波特率和代码中的 9600 是一致的。此时，串口监视器中将显示 ESP32 通过串口发送的消息“Hello World”。（如果窗口空白，请尝试按一下开发板上的 RESET 键。）

  ![Serial-Monitor](images/02-Serial-Monitor-b744258d19ff9a08b16445e07dd79b72-8f9987490ec3.webp)
- 按下开发板上的 RESET 按钮，ESP32 会重新启动，程序从上到下再次执行，串口监视器中会再次显示一句 “Hello World”。

  [观看官方演示视频（需联网）](https://docs.waveshare.net/assets/medias/02-Reset-4feb4f53f25c728e070ac00760fd6f4e.mp4)

<a id="2-arduino-程序结构"></a>

## 2. Arduino 程序结构

每个 Arduino 程序都有两个核心函数： **`setup()` 和 `loop()` 函数**。理解这两个函数的区别是学习 Arduino 编程的基础。

- `setup()` 函数：**在开发板开机或复位后只执行一次，用于初始化设置。** 常用于初始化串口通信、设置引脚模式和初始化传感器和模块等。
- `loop()` 函数：**`setup()` 执行完毕后，`loop()` 函数会无限循环执行，是程序的主体部分。**

在前面的“Hello World”示例中，`Serial.println("Hello World!");` 写在了 `setup()` 函数里，所以只会执行一次。如果想让它重复打印，可以将其移动到 `loop()` 函数中：

```cpp
void setup() {
  Serial.begin(9600);
  while (!Serial){
  };
}

void loop() {
  Serial.println("Hello World!");
  delay(1000);  // 暂停程序执行 1000 毫秒（1 秒）
}
```

这样 "Hello World!" 就会每秒打印一次。

<a id="3-官方库与文档"></a>

## 3. 官方库与文档

Arduino 之所以方便，就在于它提供了一套简单易懂的函数库和核心结构。熟悉这些函数，对于学习 Arduino 很重要。

<a id="31-hello-world-程序中的函数"></a>

### 3.1 "Hello World" 程序中的函数

回顾 "Hello World" 程序，其中用到了以下几个核心的 Arduino API：

```cpp
void setup() {
  Serial.begin(9600);
  while (!Serial){
  };
}

void loop() {
  Serial.println("Hello World!");
  delay(1000);  // 等待 1 秒
}
```

在"Hello World"程序中，我们使用了一些基础的 Arduino 函数来实现串口通信。这里对这些函数做一个快速概述，详细的用法和更多选项可以在 Arduino 官方文档中查阅。

1. **`Serial`**:

   - 这是一个预定义的对象，代表了 Arduino 开发板的硬件串口或 USB 虚拟串口。通过这个对象，我们可以让 Arduino 与电脑或其他串口设备进行文本数据的收发。
   - 在 ESP32-S3 上，它通常指的是通过 USB 连接创建的虚拟串口。
   - 相关文档：[Serial | Arduino Documentation](https://docs.arduino.cc/language-reference/en/functions/communication/serial/)
2. **`Serial.begin()`**:

   - 用于初始化串口通信，并设置串行数据传输的波特率（每秒位数）。常用速率有 9600、115200 等。**代码中设置的波特率必须与串口监视器（或接收端）设置的波特率一致**，否则可能会导致接收到的数据显示为乱码。
   - 相关文档：[Serial.begin() | Arduino Documentation](https://docs.arduino.cc/language-reference/en/functions/communication/serial/begin/)
3. **`while (!Serial)`**:

   - 等待串口连接就绪。确保连接稳定后程序继续，从而避免在串口监视器打开前就尝试发送数据导致信息丢失。
   - `Serial` 对象在 USB 串口连接实际建立之前，其布尔值评估为 `false`。一旦连接建立（例如，在电脑上打开串口监视器后），它就评估为 `true`。
   - 相关文档：[if(Serial) | Arduino Documentation](https://docs.arduino.cc/language-reference/en/functions/communication/serial/ifSerial/)
4. **`Serial.println()`**:

   - 发送数据（可以是字符串、变量、数字等）到串口，并自动换行。
   - 还有一个类似的函数 `Serial.print(data)`，它发送数据但不自动换行。
   - 相关文档：[Serial.println() | Arduino Documentation](https://docs.arduino.cc/language-reference/en/functions/communication/serial/println/)
5. **`delay()`**

   - 暂停程序执行指定的毫秒数。用于控制程序流程的时间间隔，例如控制 LED 闪烁的频率。
   - 相关文档：[delay() | Arduino Documentation](https://docs.arduino.cc/language-reference/en/functions/time/delay/)

<a id="32-如何查询官方文档"></a>

### 3.2 如何查询官方文档

1. ESP32 Arduino Core 文档：

   - 虽然许多核心 Arduino 函数在 ESP32 上同样适用，但 ESP32 芯片功能远比传统的 Arduino Uno 强大，因此它有许多特有的 API 和库（例如用于 Wi-Fi, Bluetooth, FreeRTOS 等）。
   - Arduino Core for ESP32 文档：[https://docs.espressif.com/projects/arduino-esp32/en/latest/index.html](https://docs.espressif.com/projects/arduino-esp32/en/latest/index.html)
   - Espressif 官方文档 (ESP-IDF): [https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/) （这是底层的 SDK 文档，Arduino Core 是基于此封装的）
2. Arduino 官方参考 (Arduino Reference):

   - 网址： [https://www.arduino.cc/reference/en/](https://www.arduino.cc/reference/en/)
   - 这是学习 Arduino 编程的权威官方资源。它详细列出了 Arduino 语言的核心函数、数据类型、结构以及常用库的用法。

     ![官方插图 8](images/02-Arduino-Reference-586127220737c2b8c9c09d833446255a-7adb455fff1c.webp)
   - 如何使用： 在网站上，可以直接搜索函数名（如 Serial.println），或者通过左侧的分类（Variables, Functions, Libraries 等）浏览。每个条目通常都包含函数描述、语法、参数说明、返回值以及示例代码。

     ![官方插图 9](images/02-Serach-In-Reference-9870906eea487f5b96750a94683cb733-61b6e7aef208.webp)

> **文档查询策略**
>
> 进行 ESP32 开发时，文档的查询顺序至关重要：
>
> 1. **首选 [ESP32 Arduino Core 文档](https://docs.espressif.com/projects/arduino-esp32/en/latest/index.html)**：当使用与硬件外设相关的功能（如 GPIO, I2C, SPI, Wi-Fi 等）时，应最先查阅此文档。它详细说明了 ESP32 对标准 Arduino API 的**特定实现、参数扩展和增强功能**。
> 2. **其次是 [Arduino 官方参考](https://www.arduino.cc/reference/en/)**：用于查询**通用的、跨平台的**编程语言基础（如程序结构、变量类型、基础函数等）。
>
> 养成优先查阅 ESP32 专用文档的习惯，是高效学习和开发的关键。

<a id="4-常见问题排查"></a>

## 4. 常见问题排查

> **遇到问题？试试这些解决方案**
>
> **1. 端口列表中没有出现新端口**
>
> - 检查 USB 数据线是否为数据线（而非仅充电线）
> - 确认是否正确按下了 BOOT 键（如果需要）
> - 尝试重新插拔 USB 数据线或更换 USB 端口
>
> **2. 代码上传失败**
>
> - 确认在 Arduino IDE 中选择的开发板型号是否正确
> - 检查端口选择是否正确
> - 重新尝试按 BOOT 键进入下载模式
> - 关闭其他可能占用串口的程序
>
> **3. 串口监视器显示乱码**
>
> - 检查串口监视器的波特率设置是否与代码中 `Serial.begin()` 的值一致
>
> **4. 上传成功但串口监视器无输出**
>
> - 对于原生 USB 端口的开发板，检查是否开启了 USB CDC On Boot 功能
> - 确认串口监视器连接的端口正确
> - 尝试按下开发板上的 RESET 按钮重启程序
