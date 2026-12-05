# 安装和配置 Arduino IDE

[官方原页](https://docs.waveshare.net/ESP32-Arduino-Tutorials/Arduino-IDE-Setup/) · 本地归档于 2026-12-05 · [补充教程索引](README.md)

> **重要提示：关于开发板的兼容性**
>
> 本教程的核心逻辑适用于所有 ESP32 开发板，但所有操作步骤均以 [**微雪 ESP32-S3-Zero 迷你开发板**](https://www.waveshare.net/shop/ESP32-S3-Zero.htm) 为例进行讲解。如果您使用其他型号的开发板，请根据实际情况修改相应设置。

[观看官方视频（需联网）](https://www.bilibili.com/video/BV1ChnyzaEMn/)

Arduino IDE 是一款开源开发环境，除了支持 Arduino 微控制器，还兼容包括 ESP32 在内的多种第三方开发板，使得开发者能够方便地编写和上传代码到这些强大的 Wi-Fi 和蓝牙集成芯片上，实现物联网项目。它拥有丰富的库和示例代码，广泛用于原型开发和教育领域，是初学者的首选平台。本系列教程将采用 Arduino IDE 作为开发环境。

<a id="arduino-ide-install"></a>

## 1. 下载安装 Arduino IDE

1. 前往 [Arduino 官网](https://www.arduino.cc/en/software/) 下载 Arduino IDE 安装程序。

   [![DownloadArduinoIDE](images/01-Download-Arduino-IDE-294baaa42b49cfcfe1beca78f983e3b8-5410723b529d.webp)](https://www.arduino.cc/en/software/)

   > **提示**
   >
   > 如果下载速度慢或下载失败，可以访问 [Arduino 中文社区](https://arduino.me/download)，使用网盘下载社区提供的安装包。
2. 运行安装程序安装 Arduino IDE。安装过程中建议使用默认设置，并选择**纯英文路径**进行安装。

   > **注意**
   >
   > 安装路径包含中文字符可能导致异常。

<a id="2-设置-arduino-ide"></a>

## 2. 设置 Arduino IDE

1. 安装完成后，启动 Arduino IDE。
2. 首次启动时，IDE 可能会自动下载并安装核心库文件和驱动。若操作系统弹出驱动安装或网络安全提示，建议允许。下图所示的输出窗口信息为安装过程的提示信息，属于正常现象，无需处理。

   ![ImgArduinoInit](images/01-Arduino-Init-24bc796d2db478feae1cce16cd038367-ceb3b0162673.webp)
3. Arduino IDE 默认显示英文界面，但支持切换到中文。点击"File - Preferences"打开设置。

   ![ImgOpenArduinoPreference](images/01-Open-Arduino-Preference-5678f870d9a7b7a7975b2c751a305e7b-9744d847da2a.webp)

   在设置界面找到"Language"选项，选择"中文"，然后点击"OK"。Arduino IDE 将自动重启并切换为中文界面。

   ![ImgArduinoPreferenceLanguage](images/01-Arduino-Preference-Language-450f75c7d42422c0f962dfcabc294ca9-1114c4b8ff3b.webp)
4. 此外，在“首选项”中还可调整界面缩放、字体大小、主题风格及项目默认保存位置等。

<a id="esp32-board-installation"></a>

## 3. 安装 ESP32 开发板库

要使用 Arduino IDE 对 ESP32 进行开发，需要添加 ESP32 开发板相关配置并安装相关库。

> **提示**
>
> 如果无法通过 Arduino IDE 开发板管理在线器安装，可以尝试 **[手动安装](#esp32-board-installation)**。

- 打开“文件” > “首选项”。在“设置”的“其他开发板管理器地址”中添加以下乐鑫官方国内镜像地址，已有 ESP32 国内镜像地址时替换该条目。点击“确定”保存。

  > **信息**
  >
  > 详见 [Arduino-ESP32 安装指南](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html#installing-using-arduino-ide) 中的国内镜像说明。

  ```text
  https://git.espressif.com.cn/espressif/arduino-esp32/raw/branch/gh-pages/package_esp32_index_cn.json
  ```

  ![Arduino IDE 中设置 ESP32 国内镜像地址](images/01-Arduino-ESP32-CN-Mirror-URL-9296ff18e0c94d7abcb5b6ba0acd6c30-2713bb28fe4b.webp)
- 在“开发板管理器”中搜索 `esp32`，选择版本号带 `-cn` 后缀的开发板包并安装。安装完成后重启 Arduino IDE。

  > **提示**
  >
  > 使用国内镜像时，请在开发板管理器中手动选择带 `-cn` 后缀的版本进行更新。自动更新会选择默认版本，可能导致下载失败。
  >
  > 如遇安装失败，请重试。

  ![ImgArduinoInstallESP32CN](images/01-Arduino-Install-ESP32-CN-53c4c2f4804d2a03a7235da76d38dec7-e3ed0fd7606b.webp)

- 打开 `%LOCALAPPDATA%/Arduino15/packages` 目录，检查该目录下是否有 `esp32` 文件夹，如果有，则删除。

  ![官方插图 7](images/01-Arduino-Install-ESP32-Offline-1-db5483192121d2b98cad7a14fb62a-0c662e05f833.webp)
- 打开“文件” > “首选项”。在“设置”的“其他开发板管理器地址”中添加以下乐鑫官方国内镜像地址，已有 ESP32 国内镜像地址时替换该条目。点击“确定”保存。

  > **信息**
  >
  > 详见 [Arduino-ESP32 安装指南](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html#installing-using-arduino-ide) 中的国内镜像说明。

  ```text
  https://git.espressif.com.cn/espressif/arduino-esp32/raw/branch/gh-pages/package_esp32_index_cn.json
  ```

  ![Arduino IDE 中设置 ESP32 国内镜像地址](images/01-Arduino-ESP32-CN-Mirror-URL-9296ff18e0c94d7abcb5b6ba0acd6c30-2713bb28fe4b.webp)
- 下载离线包

  [ESP32_Arduino 离线包下载地址](https://pan.baidu.com/s/1va753JphiM4d2DEJYSb13A?pwd=wxdz)

  根据需要下载对应的版本，**建议选择最新版本下载**。

  下载后双击解压文件。
- 将上一步得到的 `esp32` 文件夹，复制到 `%LOCALAPPDATA%/Arduino15/packages` 目录下

  ![官方插图 9](images/01-Arduino-Install-ESP32-Offline-2-3c0a29fd310072f8e3c0881a2ffb0-2b71423f4b41.webp)
- 重新打开 arduino，并进入开发板管理器，确认 esp32 库已安装即可。

  ![官方插图 10](images/01-Arduino-Install-ESP32-Offline-3-c9385a4a3d56a74e259e5777d9f15-4fd8c74d2c0e.webp)

- 打开 “文件” -> “首选项”，在 “设置” 界面找到 “附加开发板管理器地址”，粘贴以下链接并点击确定：

  > **信息**
  >
  > 此步骤可跳过，因为 Arduino IDE 已将 ESP32 索引到开发板管理器，但可能更新不及时。手动添加可确保第一时间获取最新的 ESP32 库。

  ```text
  https://espressif.github.io/arduino-esp32/package_esp32_index.json
  ```

  ![ImgArduinoAddESP32Global](images/01-Arduino-Add-ESP32-Global-479ac91a5957d1bcccc73ae03184ad10-da89f9031c5a.webp)
- 打开 “开发板管理器”，搜索 “esp32” 并安装。安装完成后重启 Arduino IDE 即可使用

  ![ImgArduinoInstallESP32](images/01-Arduino-Install-ESP32-df203b8eff020725ded235ad2c3ca4ad-e130c7aa4fc4.webp)

<a id="arduino-library-installation"></a>

## 4. 安装库（按需）

在 Arduino 生态系统中，"库（Library）"是预先编写的代码包，用于简化特定任务的编程，比如驱动传感器、控制显示屏、网络连接或数据处理。使用库可以避免从零开始编写代码，让开发者专注于项目核心逻辑，提升开发效率。

根据库的来源和分发方式，有以下几种常见的安装方法：

大部分库都可以通过 Arduino IDE 的库管理器安装。

1. 在菜单栏中选择"**工具 > 管理库…**"，或点击侧边栏的 **库管理器图标**。
2. 在搜索栏中输入目标库名称，搜索结果按字母顺序显示。你可以查看库的描述和作者信息。找到需要的库后，点击"**安装**"按钮，系统默认安装最新版本。

   ![官方插图 13](images/01-Arduino-Install-Libray-Manager-0e2b133c0eff0fd76533e2a5a49868-eb5362a76242.webp)
3. 等待安装完成即可。

此方法适用于一次性安装我们随产品示例程序包提供的、包含一个或多个库的文件夹。这些库通常是为确保示例能稳定运行而经过特别筛选或适配的版本。

1. 找到你下载并解压的产品示例程序包。通常，所有必需的库文件都会被统一存放在一个名为 `libraries` 的文件夹内。
2. 将该 `libraries` 文件夹下的 **所有子文件夹**，完整地复制到 Arduino IDE 库文件夹中。

   > **如何找到 Arduino 库文件夹？**
   >
   > Arduino 库文件夹的默认路径通常是：`C:\Users\<你的用户名>\Documents\Arduino\libraries`。
   >
   > 你也可以在 Arduino IDE 中通过 **文件 > 首选项**，查看“**项目文件夹位置**”来快速定位。库文件夹 (`libraries`) 就位于该路径下。 如果 `libraries` 文件夹不存在，你可以手动创建一个。
3. 重启 Arduino IDE，以确保所有新安装的库都被正确加载。

这是一种半自动的手动安装方式，适用于从网上下载的 `.zip` 格式的库文件。

1. 在菜单栏中，选择 “项目 > 导入库 > 添加 .ZIP 库…”。

   ![通过 zip 安装库](images/01-Arduino-Install-Libray-Zip-31d7af087ea7ec01083b6cfa7bab007d-f008ac324eb7.webp)
2. 在弹出的文件选择对话框中，找到并选中已下载的 `.zip` 库文件，然后点击“打开”。
3. IDE 会自动解压该文件并将其放置在正确的库文件夹中。

<a id="5-arduino-ide-界面介绍"></a>

## 5. Arduino IDE 界面介绍

![Arduino IDE 界面介绍](images/01-Arduino-IDE-Info-b48120549e4d40cc88f79052dd501b9b-e5bf727c13f3.webp)
