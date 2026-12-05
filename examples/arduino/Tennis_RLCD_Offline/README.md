# Tennis 离线桌面终端原型

适用于微雪 **ESP32-S3-RLCD-4.2 非触摸版**。余场来自 Tennis 的绿茵截图回放，不代表今天的实时库存。上电后显示绿茵网球中心、2026-11-23 18:00–20:00、每小时 ¥150、合计 ¥300，保留「部分覆盖」和「场号待确认」。

**长按 KEY 约 1 秒**切换余场页与二维码测试页。用手机扫测试码，预期识别为 [微雪 ESP32-S3-RLCD-4.2 公开文档](https://docs.waveshare.net/ESP32-S3-RLCD-4.2/)。测试码是固件内置图案，板卡无需联网。

## 编译与烧录

在 Arduino IDE 打开 [Tennis_RLCD_Offline.ino](Tennis_RLCD_Offline.ino)，使用 Arduino-ESP32 3.3.12、非触摸版仓库随附的 LVGL 9.3.0 和[非触摸版板卡设置](../../../README.md#当前开发板的-arduino-示例)。连接 USB，选择开发板实际串口后上传。

余场数据来自 Tennis 的 `fixtures/green_20261123.json`、`ReplayCollector` 和同场连打规则判定。可以查看[生成数据](src/data/TennisReplay.generated.h)和[二维码矩阵](src/data/TennisTestQr.generated.h)。屏幕驱动与 LVGL 适配来自微雪 `09_LVGL_V9_Test`，思源黑体字库和许可随示例提供。

从克隆仓库的根目录重新生成历史回放数据：

```sh
python3 examples/arduino/Tennis_RLCD_Offline/tools/export_replay.py --tennis-root vendor/tennis
```

编译直接使用随草图保存的两个数据头文件。若需要重现数据，可使用 [Tennis 回放导出脚本](tools/export_replay.py)和 [macOS 二维码生成脚本](tools/generate_test_qr.swift)。

2026-12-05 实机验证通过。Arduino 烧录并回读校验成功，用户确认余场页内容正确，长按 KEY 后手机扫出了预期网址。
