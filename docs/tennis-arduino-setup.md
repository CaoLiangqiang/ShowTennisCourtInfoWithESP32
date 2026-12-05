# Tennis RLCD Arduino 编译说明

本文用于微雪 ESP32-S3-RLCD-4.2 **非触摸版**的三个 Tennis 草图。已在
macOS、Arduino CLI 1.6.0 和 Arduino-ESP32 3.3.12 下核对；仅编译时不需要
连接开发板。

## 前提条件

- macOS，具备 `bash` 和 `shasum`；首次安装板卡内核时可访问互联网。
- Arduino CLI。辅助脚本优先使用 `PATH` 中的 `arduino-cli`，其次使用 Arduino
  IDE 内置的
  `/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli`。
- 克隆中必须带有 `vendor/arduino/libraries`，不能用 Library Manager 安装的 LVGL
  替代该目录。

脚本把板卡包、索引、下载缓存和空 sketchbook 放在 `.local/arduino/`，把编译产物
放在 `build/arduino/`。这两处均被 Git 忽略，因此不会修改全局 Arduino IDE 或 CLI
配置。

## 从干净克隆开始编译

在仓库根目录运行以下完整的首次编译命令：

```bash
tools/arduino/build-tennis.sh --install-core all
```

`--install-core` 会从 Espressif 官方包索引下载并安装精确的
`esp32:esp32@3.3.12` 到 `.local/arduino/data`。此后不需要网络：

```bash
tools/arduino/build-tennis.sh all
```

将 `all` 换成 `offline`、`vps` 或 `direct` 可只编译一个草图。如果 CLI 不在
`PATH` 中且未安装在标准 macOS Arduino IDE 位置，可设置
`ARDUINO_CLI=/path/to/arduino-cli`。`ARDUINO_BUILD_DIR=/tmp/rlcd` 可改变产物目录；
`ARDUINO_STATE_DIR=/tmp/rlcd-arduino` 可使用一次性的板卡包状态目录。

脚本固定使用以下 FQBN：

```text
esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,FlashMode=qio,PartitionScheme=app3M_fat9M_16MB,USBMode=hwcdc,CDCOnBoot=cdc
```

生成的固件在 `build/arduino/Tennis_RLCD_{Offline,VPS,Direct}/`。

## 固件依赖与可复现性

三个 Tennis 草图只需要 ESP32 core 与项目内置的 LVGL 9.3.0，没有 Library Manager
依赖。直连草图使用的 `WiFi`、`HTTPClient`、`WiFiClientSecure`、`Preferences` 都由
ESP32 core 提供。编译命令通过 `--libraries vendor/arduino/libraries` 显式指定依赖，
不依赖 Arduino IDE 的 sketchbook。

`vendor/arduino/libraries/lvgl/` 是完整的 Waveshare LVGL 9.3.0 库。它同级的
`vendor/arduino/libraries/lv_conf.h` 是实际纳入版本控制的 LVGL 配置；LVGL 的
`src/lv_conf_internal.h` 会回退加载这个同级文件。辅助脚本在编译前会校验
`version=9.3.0` 和配置文件 SHA-256：

```text
e9f96d480ebb5ae27a2eb0f524fa5028a4e56e7f2e0be001a6173b0eb459fa4a
```

该配置本身是 Waveshare 上游已跟踪的文件，不是未记录的本地修改。屏驱动的
`#define AlgorithmOptimization 3` 不属于 LVGL：每个 Tennis 草图各自的
`display_bsp.h` 中保留了它，因此会随草图源码一起被克隆和编译。

## 上传

先编译目标草图。将开发板置入可上传状态，并把 `PORT` 换成实际 macOS 串口路径，
可按下面方式上传离线固件（命令会重新编译并请求上传后校验）：

```bash
CLI="${ARDUINO_CLI:-/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli}"
FQBN='esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,FlashMode=qio,PartitionScheme=app3M_fat9M_16MB,USBMode=hwcdc,CDCOnBoot=cdc'
PORT=/dev/cu.usbmodemXXXX
"$CLI" compile --config-file .local/arduino/arduino-cli.yaml --fqbn "$FQBN" \
  --libraries vendor/arduino/libraries --build-path build/arduino/Tennis_RLCD_Offline \
  --clean --upload --verify --port "$PORT" examples/arduino/Tennis_RLCD_Offline
```

上传 VPS 或 Wi-Fi 直连固件时，将命令中两个 `Tennis_RLCD_Offline` 分别改为
`Tennis_RLCD_VPS` 或 `Tennis_RLCD_Direct`。上传会改变开发板，但不会配置服务端。

仅 Wi-Fi 直连固件需要在上传后配网。私有 VPS 连接资料、端点、证书和设备令牌的
准备方法见 [VPS 运维说明](tennis-vps-operations.md)。资料已按该说明放入本机私有
目录后，运行：

```bash
./tools/tennis/provision-existing-vps.sh "$PORT"
```

该命令会从受控 VPS 读取设备令牌，调用直连草图的 USB 配网程序，并在本机提示输入
2.4 GHz Wi-Fi 凭据。不要把端点、令牌、证书或 Wi-Fi 密码提交到仓库或写入命令历史。
