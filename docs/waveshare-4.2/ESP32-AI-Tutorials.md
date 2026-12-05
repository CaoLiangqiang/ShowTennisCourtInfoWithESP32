# ESP32-S3-RLCD-4.2 小智 AI 应用教程

[微雪官方原页](https://docs.waveshare.net/ESP32-S3-RLCD-4.2/ESP32-AI-Tutorials/) · 本地归档于 2026-12-05 · [文档索引](README.md)

欢迎来到微雪 AI 应用教程！

本教程旨在帮助开发者掌握如何为微雪电子支持 AI 应用的 ESP32 系列开发板快速搭建 AI 智能体。教程包含小智 AI 、OpenClaw 、ESP-Claw 等应用指南，您可根据自身需求选择对应的教程进行学习。

- [小智 AI 应用参考教程](XiaoZhi_AI.md)
- [OpenClaw 应用参考教程](https://docs.waveshare.net/MimiClaw/)
- [ESP-Claw 应用参考教程](https://docs.waveshare.net/ESPClaw/)

---

<a id="xiaozhi-supported-products"></a>

### 小智 AI 适配产品列表

> **信息**
>
> 部分型号的固件通用，例如 ESP32-S3-LCD-1.85 和 ESP32-S3-Touch-LCD-1.85 可使用同一固件。

> **信息**
>
> 部分型号分为V1和V2两个版本，根据产品选择对应固件下载

| 型号 | 固件版本 | 地址 | 备注 |
| --- | --- | --- | --- |
| ESP32-C5-Touch-LCD-1.69 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-Touch-AMOLED-1.32 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-Touch-AMOLED-1.43 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-LCD-1.69 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-Touch-LCD-1.83 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-Touch-AMOLED-1.8 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-Touch-AMOLED-2.06 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-Touch-AMOLED-2.16 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-Touch-LCD-1.54 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-C6-ePaper-1.54 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-ePaper-3.97 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-NANO-10.1-A | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-3.4C | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-10.1 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-4B | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-4C | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-7 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-7B | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-8 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-3.5 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-4.3 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-P4-WIFI6-Touch-LCD-5 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-AMOLED-1.32 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-3.49 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-ePaper-1.54 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | 固件分为v1和v2两个版本，根据产品选择对应固件下载 |
| ESP32-S3-Touch-AMOLED-1.75 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-AMOLED-1.75C | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-1.83 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-1.85C-BOX | v2.5.2 | [微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | 固件分为v1和v2两个版本，根据产品选择对应固件下载 |
| ESP32-S3-LCD-1.85 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-1.85 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-AMOLED-1.8 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-AMOLED-2.06 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-3.5B | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-3.5 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-RLCD-4.2 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-AUDIO-Board | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-4B | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-4.3C | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-1.46 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-1.54 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-LCD-0.85 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-ePaper-3.97 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-AMOLED-1.43C | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-AMOLED-2.16 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-CAM-XX | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | 支持接入微雪 3.5 、 2.8 、 2 、 1.83 英寸等显示屏模块，根据接入的显示屏模块不同，对应不同的固件 |
| ESP32-S3-Touch-LCD-1.85B | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-RGB-Matrix | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-S3-Touch-LCD-7C-BOX | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |
| ESP32-Touch-LCD-3.5 | v2.5.2 | [小智GitHub](https://github.com/78/xiaozhi-esp32/releases)或[微雪GitHub](https://github.com/waveshareteam/ESP32-AIChats/tree/master/xiaozhi-esp32) | - |

---
