# 相关资料

[微雪官方原页](https://docs.waveshare.net/ESP32-S3-RLCD-4.2/Resources-And-Documents/) · 本地归档于 2026-12-05 · [文档索引](README.md)

<a id="example-program"></a>

## 1. 示例程序

- [ESP32-S3-RLCD-4.2 示例程序（Gitee 仓库）](https://gitee.com/waveshare/ESP32-S3-RLCD-4.2)
- [ESP32-S3-RLCD-4.2 示例程序（本地仓库）](../../upstream/ESP32-S3-RLCD-4.2/) · [GitHub 原页](https://github.com/waveshareteam/ESP32-S3-RLCD-4.2)
- [ESP32-S3-RLCD-4.2 出厂固件目录（Gitee）](https://gitee.com/waveshare/esp32-s3-rlcd-4.2/tree/main/firmware)
- [ESP32-S3-RLCD-4.2 出厂固件目录（GitHub）](../../upstream/ESP32-S3-RLCD-4.2/firmware/README_ZH.md) · [GitHub 原页](https://github.com/waveshareteam/ESP32-S3-RLCD-4.2/tree/main/firmware)
- [ESP32-S3-RLCD-4.2 示例程序包（官网发布快照）](../../upstream/ESP32-S3-RLCD-4.2-Demo.zip) · [官网原包](https://files.waveshare.net/wiki/ESP32-S3-RLCD-4.2/ESP32-S3-RLCD-4.2-Demo.zip)

日常开发优先使用上表的 GitHub 仓库本地副本。

<a id="hardware"></a>

## 2. 硬件资料

- [ESP32-S3-RLCD-4.2 原理图](manuals/ESP32-S3-RLCD-4.2-Schematic.pdf) · [官方 PDF](https://www.waveshare.net/w/upload/e/e6/ESP32-S3-RLCD-4.2-schematic.pdf)
- [ESP32-S3-RLCD-4.2 V1 版本结构与尺寸](../../upstream/ESP32-S3-RLCD-4.2/hardware/mechanical/ESP32-S3-RLCD-4.2/ESP32-S3-RLCD-4.2-V1.rar) · [本地尺寸图 PDF](manuals/ESP32-S3-RLCD-4.2-V1-Dimensions.pdf) · [官方原包](https://www.waveshare.net/w/upload/f/f2/ESP32-S3-RLCD-4.2-3dFile.rar)
- [ESP32-S3-RLCD-4.2 V2 版本结构与尺寸](../../upstream/ESP32-S3-RLCD-4.2/hardware/mechanical/ESP32-S3-RLCD-4.2/ESP32-S3-RLCD-4.2-V2.zip) · [本地尺寸图 PDF](manuals/ESP32-S3-RLCD-4.2-V2-Dimensions.pdf) · [官方原包](https://www.waveshare.net/w/upload/9/91/ESP32-S3-RLCD-4.2_20261010.zip)

<a id="manuals"></a>

## 3. 技术手册

- **ESP32-S3 芯片官方手册**

  - 技术规格书：[中文版](manuals/esp32-s3_datasheet_cn.pdf) · [官方 PDF](https://documentation.espressif.com/esp32-s3_datasheet_cn.pdf) | [英文版](manuals/esp32-s3_datasheet_en.pdf) · [官方 PDF](https://documentation.espressif.com/esp32-s3_datasheet_en.pdf)
  - 技术参考手册：[中文版](manuals/esp32-s3_technical_reference_manual_cn.pdf) · [官方 PDF](https://documentation.espressif.com/esp32-s3_technical_reference_manual_cn.pdf) | [英文版](manuals/esp32-s3_technical_reference_manual_en.pdf) · [官方 PDF](https://documentation.espressif.com/esp32-s3_technical_reference_manual_en.pdf)
- **数据手册**

  - [ST7305 数据手册](manuals/ST7305-Datasheet.pdf) · [官方 PDF](https://www.waveshare.net/w/upload/5/5d/ST_7305_V0_2.pdf)
  - [ES8311 数据手册](manuals/ES8311-Datasheet.pdf) · [官方 PDF](https://www.waveshare.net/w/upload/6/65/ES8311.DS.pdf)
  - [PCF85063 数据手册](manuals/PCF85063-Datasheet.pdf) · [官方 PDF](https://www.waveshare.net/w/upload/c/c0/Pcf85063atl1118-NdPQpTGE-loeW7GbZ7.pdf)
  - [SHTC3 数据手册](manuals/SHTC3-Datasheet.pdf) · [官方 PDF](https://www.waveshare.net/w/upload/3/33/SHTC3_Datasheet.pdf)

<a id="community-projects"></a>

## 4. 社区示例展示

> **信息**
>
> 以下项目由社区创作者独立维护，微雪无法提供技术支持，相关内容以项目页面为准。

更多社区固件见 [ESP32-S3-RLCD-4.2 固件社区设备页](https://hub.waveshare.net/devices/ESP32-S3-RLCD-4.2?utm_source=docs&utm_medium=product-page&utm_content=resources)。

<a id="quotaframe"></a>

### wulu - QuotaFrame AI 用量显示

![ESP32-S3-RLCD-4.2 上的 QuotaFrame 时钟、温湿度和用量百分比](images/QuotaFrame-RLCD-4.2-Clock.webp)

时钟界面。图片来源：eMUQI — [QuotaFrame 项目](https://github.com/eMUQI/QuotaFrame)。

![ESP32-S3-RLCD-4.2 上的 QuotaFrame Codex 与 Claude 用量详情及重置倒计时](images/QuotaFrame-RLCD-4.2-Usage.webp)

用量详情。图片来源：eMUQI — [QuotaFrame 项目](https://github.com/eMUQI/QuotaFrame)。

QuotaFrame 在 ESP32-S3-RLCD-4.2 上显示 Codex、Claude 和 Gemini 中所选两项服务的用量百分比及额度重置倒计时，数据由桌面端 QuotaFrame Bridge 通过蓝牙同步。

- 项目主页：[https://quotaframe.com/](https://quotaframe.com/)
- 固件与在线烧录（微雪固件社区）：[https://hub.waveshare.net/projects/WS-2VH3ZNEU?device=ESP32-S3-RLCD-4.2](https://hub.waveshare.net/projects/WS-2VH3ZNEU?device=ESP32-S3-RLCD-4.2)
- 固件与桌面端源码（GitHub 仓库）：[https://github.com/eMUQI/QuotaFrame](https://github.com/eMUQI/QuotaFrame)

<a id="会说话的桌面-ai-助手番茄钟备忘录音乐"></a>

### 会说话的桌面 AI 助手（番茄钟/备忘录/音乐）

[观看视频（需联网）](https://www.bilibili.com/video/BV1PsfhBCEqA/)

- Bilibili: [https://www.bilibili.com/video/BV1PsfhBCEqA](https://www.bilibili.com/video/BV1PsfhBCEqA)
- GitHub: [https://github.com/ZhouhaoJiang/xiaozhi-esp32](https://github.com/ZhouhaoJiang/xiaozhi-esp32)
- 外壳模型: [MakerWorld](https://makerworld.com.cn/zh/models/2193615-hui-shuo-hua-de-zhuo-mian-ai-zhu-shou-fan-qie-zhon#profileId-2462674)

<a id="waveshare-rlcd-demo"></a>

### Volos Projects - RLCD 显示示例

- GitHub: [https://github.com/VolosR/waveshareLRCL](https://github.com/VolosR/waveshareLRCL)

<a id="rlcd-smart-clock"></a>

### J H - RLCD 智能时钟

![RLCD 智能时钟界面](images/community-rlcd-smart-clock.webp)

图片来源：JasonHEngineering，[RLCD 智能时钟界面原图](https://github.com/user-attachments/assets/17733e5d-e06e-40ba-b1f4-c91c242011e1)。

- GitHub: [https://github.com/JasonHEngineering/waveshare_RLCD_400x300_monochrome](https://github.com/JasonHEngineering/waveshare_RLCD_400x300_monochrome)

<a id="ebike-dashboard"></a>

### Volos Projects - 电动自行车仪表

- GitHub: [https://github.com/VolosR/eBikeRLCD](https://github.com/VolosR/eBikeRLCD)

<a id="ntp-mp3-clock"></a>

### Rubikrubi - NTP 时钟与 MP3 闹钟

![ESP32-S3-RLCD-4.2 上的 NTP 时钟](images/community-zegar-waveshare-esp32-s3-4-2-cala-rlcd-1.webp)

图片来源：Rubikrubi — [zegar-WAVESHARE-ESP32-S3-4-2-cala-RLCD 图片](https://raw.githubusercontent.com/Rubikrubi/zegar-WAVESHARE-ESP32-S3-4-2-cala-RLCD/d68b1a7f34d00fed613926f804ea08809cdc6e01/foto%201.png)。

![ESP32-S3-RLCD-4.2 上带 MP3 闹钟的 NTP 时钟](images/community-zegar-waveshare-esp32-s3-4-2-cala-rlcd-2.webp)

图片来源：Rubikrubi — [zegar-WAVESHARE-ESP32-S3-4-2-cala-RLCD 图片](https://raw.githubusercontent.com/Rubikrubi/zegar-WAVESHARE-ESP32-S3-4-2-cala-RLCD/d68b1a7f34d00fed613926f804ea08809cdc6e01/foto%202.png)。

- GitHub: [https://github.com/Rubikrubi/zegar-WAVESHARE-ESP32-S3-4-2-cala-RLCD](https://github.com/Rubikrubi/zegar-WAVESHARE-ESP32-S3-4-2-cala-RLCD)

<a id="solaros"></a>

### Marton Juhasz - SolarOS 运行环境

![ESP32-S3-RLCD-4.2 上运行的 SolarOS](images/ESP32-S3-RLCD-4.2.webp)

图片来源：Marton Juhasz（nilseuropa），见 [SolarOS 项目展示](https://www.reddit.com/r/cyberDeck/comments/1uemtp6/solaros/)。

- GitHub: [https://github.com/nilseuropa/solar_os](https://github.com/nilseuropa/solar_os)

<a id="trmnl-firmware"></a>

### Lalo - TRMNL 信息显示固件

![ESP32-S3-RLCD-4.2 上的 TRMNL 界面](images/community-trmnl-waveshare-esp32-s3-rlcd-4-2.webp)

图片来源：la-lo-go — [trmnl-waveshare-esp32-s3-rlcd-4.2 图片](https://raw.githubusercontent.com/la-lo-go/trmnl-waveshare-esp32-s3-rlcd-4.2/a4ca7257247aac667aabca94d7ce76e1bb6cdc3d/docs/image.png)。

- GitHub: [https://github.com/la-lo-go/trmnl-waveshare-esp32-s3-rlcd-4.2](https://github.com/la-lo-go/trmnl-waveshare-esp32-s3-rlcd-4.2)

<a id="rlcd-clock"></a>

### SixSigmaEngineer - RLCD 时钟

![ESP32-S3-RLCD-4.2 上的时钟界面](images/community-waveshareesp32clock.webp)

图片来源：SixSigmaEngineer — [waveshareesp32clock 图片](https://raw.githubusercontent.com/SixSigmaEngineer/waveshareesp32clock/f15f003f9aad6de4747156146324e1cedf38515a/images/clock-face.png)。

- GitHub: [https://github.com/SixSigmaEngineer/waveshareesp32clock](https://github.com/SixSigmaEngineer/waveshareesp32clock)

<a id="solarterm"></a>

### Marton Juhasz - SolarTerm 便携终端外壳

![基于 ESP32-S3-RLCD-4.2 构建的 SolarTerm 终端](images/community-solar-term.webp)

图片来源：nilseuropa — [solar_term 图片](https://raw.githubusercontent.com/nilseuropa/solar_term/2c645f58da0f34550f0ebea708c507698cbce51c/doc/rlcd/oribuild.jpg)。

- GitHub: [https://github.com/nilseuropa/solar_term](https://github.com/nilseuropa/solar_term)

<a id="bubble-universe"></a>

### Movie Vertigo - Bubble Universe 动画

- GitHub: [https://github.com/movievertigo/Waveshare-RLCD4.2-BubbleUniverse/](https://github.com/movievertigo/Waveshare-RLCD4.2-BubbleUniverse/)
