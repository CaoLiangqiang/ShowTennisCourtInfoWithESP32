# ESP32-S3-RLCD-4.2 固件烧录

[微雪官方原页](https://docs.waveshare.net/ESP32-S3-RLCD-4.2/Firmware-Flashing/) · 本地归档于 2026-12-05 · [文档索引](README.md)

综合示例即出厂预装固件，烧录后可恢复出厂演示并检查板载功能。

- 固件：[ESP32-S3-RLCD-4.2 综合示例固件](../../firmware/ESP32-S3-RLCD-4.2_FactoryOnly_20260120.bin) · [官方 BIN](https://files.waveshare.net/firmware/files/d0591315a722/ESP32-S3-RLCD-4.2_FactoryOnly_20260120.bin)
- 烧录地址：`0x0`

此固件适用于 ESP32-S3-RLCD-4.2。

- Flash 固件的烧录
- Flash 固件的擦除

以下步骤适用于烧录本页提供的固件。

- 下载并解压乐鑫官方烧录工具 Flash Download Tool（[下载地址](https://dl.espressif.com/public/flash_download_tool.zip)）
- 运行 Flash Download Tool，根据开发板的主控芯片与下载接口选择对应选项。下图以 ESP32-S3 与 USB 为例，实际选项以产品硬件设计为准

  ![Flash 固件烧写 步骤 1](images/Flash.webp)
- 参数设置

  - 选择与开发板所对应的 COM 口
  - 选择 BAUD 为最高的 1152000
  - 点击该行的“...”按钮，选择微雪提供的 bin 文件，并在其右侧手动填写本页上方给出的烧录地址（比如 `0x00`），同时勾选该行最左侧的复选框
  - 点击 **START** 开始烧录

  ![Flash 固件烧写 步骤 2](images/Flash-upload-01.webp)
- 等待烧录完成（烧录过程需要一定时间，请耐心等待）
- 按下复位键，观察运行现象

  ![Flash 固件烧写 步骤 3](images/Flash-upload-02.webp)

> **提示**
>
> 若出现一直处于“等待上电同步中”的情况，需按住“boot”重新上电，进下载模式即可解决

> **提示**
>
> 点击 **ERASE** 即可擦除整片 flash。若擦除失败或设备无响应，请按住 **BOOT** 重新上电进入下载模式后重试。

- 下载并解压乐鑫官方烧录工具 Flash Download Tool（[下载地址](https://dl.espressif.com/public/flash_download_tool.zip)）
- 运行 Flash Download Tool，根据开发板的主控芯片与下载接口选择对应选项。下图以 ESP32-S3 与 USB 为例，实际选项以产品硬件设计为准

  ![Flash 固件擦除 步骤 1](images/Flash.webp)
- 选择设备对应的 COM 口，**不选择任何 bin 文件**，点击 **START**

  ![Flash 固件擦除 步骤 2](images/Flash-erase-01.webp)
- 等待上述操作完成后，点击 **ERASE** 进行擦除

  ![Flash 固件擦除 步骤 3](images/Flash-erase-02.webp)
- 等待擦除完成

  ![Flash 固件擦除 步骤 4](images/Flash-upload-02.webp)
