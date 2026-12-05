# 微雪 ESP32-S3-RLCD-4.2 开发资料

当前实机是 **ESP32-S3-RLCD-4.2 非触摸版**。 [微雪官方概览](https://docs.waveshare.net/ESP32-S3-RLCD-4.2/)

- [本地文档、图片和手册](docs/waveshare-4.2/README.md)
- [官方源码本地副本](upstream/ESP32-S3-RLCD-4.2/)
- [20260120 出厂恢复固件](firmware/ESP32-S3-RLCD-4.2_FactoryOnly_20260120.bin)

## 换电脑继续开发 Tennis 终端

在新电脑克隆公开仓库：

```sh
git clone https://github.com/CaoLiangqiang/ShowTennisCourtInfoWithESP32.git ESP32-S3-RLCD-4.2
cd ESP32-S3-RLCD-4.2
```

也可以用项目的 `ESP32-S3-RLCD-4.2.bundle` 代替克隆地址。把私下传输的 `Tennis-Private-Migration.zip` 解压到克隆根目录。首次配网使用 `.local/vps-access/`，重建服务端和重新生成离线回放使用 `vendor/tennis/`。

```sh
(umask 077; unzip /path/to/Tennis-Private-Migration.zip)
```

1. 按 [Arduino 环境与烧录](docs/tennis-arduino-setup.md)安装工具链和板卡核心，编译 `Tennis_RLCD_Direct`。LVGL、屏幕驱动、字库和回放数据均随仓库保存。
2. 按 [Tennis VPS 访问、配网与运维](docs/tennis-vps-operations.md)登录现有 VPS，给开发板配置 2.4 GHz Wi‑Fi，再验证绿茵余场和采集时间。登录使用自己的 SSH 凭据，配网工具经 SSH 临时读取设备令牌。
3. 源码和回放可以离线查看。解压私有迁移包后，Tennis 服务端源码、历史验收数据及资料位于 `vendor/tennis/`。依赖版本与来源见[依赖索引](vendor/README.md)。

完整官方源码镜像、Release 附件、生成的构建目录和录音属于原电脑的本地归档。官方源码可以按下文的固定提交补齐。

## 当前开发板的 Arduino 示例

编译使用 Arduino-ESP32 **3.3.12** 和仓库自带的 LVGL **9.3.0**。官方 `09_LVGL_V9_Test` 已在实机通过测试，两张黑白图约每 1.5 秒自动切换。 [官方示例源码](https://github.com/waveshareteam/ESP32-S3-RLCD-4.2/blob/53d236e9e34da88e90733a863b818aad2f7ced87/examples/arduino/examples/09_LVGL_V9_Test/09_LVGL_V9_Test.ino) · [非触摸版 Arduino 教程](docs/waveshare-4.2/Arduino.md)

[RLCD 单行文字示例](examples/arduino/RLCD_Custom_Text/README.md)由同一例程的屏幕驱动和 LVGL 适配层派生。修改草图中的 `kDisplayText` 即可更换显示文字。

[RLCD USB 录音示例](examples/arduino/RLCD_USB_Audio/README.md)使用板载双麦克风采集音频，经 USB 串口保存为 Mac 上的 WAV 文件。

[Tennis 离线终端原型](examples/arduino/Tennis_RLCD_Offline/README.md)展示关注场地的历史余场。长按 KEY 在余场与二维码测试页之间切换。 [产品设计稿](docs/tennis-terminal-prd.md)

[Tennis VPS 联调示例](examples/arduino/Tennis_RLCD_VPS/README.md)通过本机 SSH 和 USB 串口转发真实登录码与查询状态。

[Tennis Wi-Fi 直连示例](examples/arduino/Tennis_RLCD_Direct/Tennis_RLCD_Direct.ino)通过 Wi-Fi 请求 VPS 的 HTTPS 快照，显示绿茵余场与采集时间。微信登录失效后，屏幕可显示 VPS 官方微信窗口的二维码。本人通过手机微信确认后，屏幕清除二维码并等待新一轮余场。首次配网使用 [USB 配网工具](examples/arduino/Tennis_RLCD_Direct/tools/provision.py)，服务器设置见 [VPS 运维手册](docs/tennis-vps-operations.md)。

[Tennis 语音查询原型](examples/arduino/Tennis_RLCD_Voice/README.md)用 BOOT 录音，由 VPS 识别查询条件，长按 KEY 确认后显示真实余场。

| Arduino IDE 菜单项 | 非触摸版配置 |
| --- | --- |
| Board | ESP32S3 Dev Module |
| Flash Size | 16MB (128Mb) |
| Flash Mode | QIO |
| Partition Scheme | 16M Flash (3MB APP/9.9MB FATFS) |
| PSRAM | OPI PSRAM |
| USB Mode | Hardware CDC and JTAG |
| USB CDC On Boot | Enabled |

[非触摸版官方板卡配置](https://github.com/waveshareteam/ESP32-S3-RLCD-4.2/blob/53d236e9e34da88e90733a863b818aad2f7ced87/.github/product.json) · [出厂工程中文说明](https://github.com/waveshareteam/ESP32-S3-RLCD-4.2/blob/53d236e9e34da88e90733a863b818aad2f7ced87/examples/factory/README_ZH.md)

## 仓库版本与固件恢复

- **非触摸版**固定在 `53d236e9e34da88e90733a863b818aad2f7ced87`。20260120 恢复固件的 SHA-256 为 `d0591315a722d33f4a08931a0341ab840a6c15c56b289d621e8fc18bec8d55a8`。 [微雪 GitHub 提交](https://github.com/waveshareteam/ESP32-S3-RLCD-4.2/tree/53d236e9e34da88e90733a863b818aad2f7ced87) · [本地固件烧录说明](docs/waveshare-4.2/Firmware-Flashing.md)
- **非触摸版 GitHub Releases**保存了 v1.1.0 和 v1.2.0 的发布说明及全部 24 个发布附件。 [本地发布附件索引](upstream/ESP32-S3-RLCD-4.2-releases/README.md)
- **非触摸版官网旧版示例包**含 20260120 出厂固件和小智 v2.1.0，SHA-256 为 `1162a2c13c65f0caf4b2f21ff4b7529acb640ac1a152a38c708c66d8d0f3796e`。 [本地示例 ZIP](upstream/ESP32-S3-RLCD-4.2-Demo.zip) · [微雪原始下载包](https://files.waveshare.net/wiki/ESP32-S3-RLCD-4.2/ESP32-S3-RLCD-4.2-Demo.zip)

在新电脑补齐完整官方源码镜像时，在仓库根目录运行：

```sh
git clone https://github.com/waveshareteam/ESP32-S3-RLCD-4.2.git upstream/ESP32-S3-RLCD-4.2
git -C upstream/ESP32-S3-RLCD-4.2 checkout --detach 53d236e9e34da88e90733a863b818aad2f7ced87
```
