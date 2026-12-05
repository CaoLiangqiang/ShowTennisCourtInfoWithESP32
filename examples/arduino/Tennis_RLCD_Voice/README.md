# Tennis 语音查询原型

适用于 ESP32-S3-RLCD-4.2 非触摸版。首次使用先完成 [直连终端配网](../../../docs/tennis-vps-operations.md) 并确认 `CAL` 页已连到 VPS。

1. 在 `CAL` 页一直按住 `BOOT`。出现 `REC` 后对着板上的麦克风说「明天晚上六点到八点」，说完松手。原型沿用当前场馆绿茵，也可以说出完整日期，例如「十二月七日，晚上六点到八点」。
2. 等待 `VOICE` 页显示场地、日期、星期和 24 小时时段。确认无误后长按 `KEY` 约 0.7 秒，按这组条件查询并回到日历。短按 `KEY` 返回，或再次按住 `BOOT` 重说。
3. 查看选中日期的余场图标和 `CAP`。口述条件用于本次查看，长期监控时段由 `SET` 页面保存。

显示 `SAY AGAIN` 时按住 `BOOT` 重说。下方的 `DATE` 提示补充明确日期，`AM/PM + HOURS` 提示补全早晚和整点区间，`GREEN` 提示场馆名需要核对。可以说「明天早上七点到八点」或「周六晚上六点到八点」。若今天正好是周六，说「今天」或「下周六」可以明确日期。

相对日期以 VPS 的北京时间计算。`明早`、`明晚` 也可用。请在预览页核对星期和完整时段，特别是 `07:00–08:00` 与 `19:00–20:00` 这样的早晚差异。重说提示页不会提交查询。

## 编译与烧录

在项目根目录编译。脚本从实时日历和已验证的 USB 录音示例组装草图，并将产物存到
`build/arduino/Tennis_RLCD_Voice/`。

```sh
tools/arduino/build-tennis.sh voice
```

第一次使用项目本地 Arduino 环境时加上 `--install-core`。把下面的串口换成当前设备的实际端口。

```sh
port=/dev/cu.usbmodem1101
arduino-cli --config-file .local/arduino/arduino-cli.yaml upload \
  --fqbn esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,FlashMode=qio,PartitionScheme=app3M_fat9M_16MB,USBMode=hwcdc,CDCOnBoot=cdc \
  --port "$port" --input-dir build/arduino/Tennis_RLCD_Voice --verify \
  examples/arduino/Tennis_RLCD_Direct
```

## VPS

VPS 在独立 Python 环境中运行 `sherpa-onnx` 中文识别器。模型校验、服务配置和接口验证命令见 [语音查询 VPS 部署](../../../docs/tennis-vps-operations.md#8-语音查询-vps-部署)。

板端通过原有认证 HTTPS 地址发送 `16 kHz`、`16 bit` 单声道 PCM，录音最长 5 秒。
VPS 在内存中识别并返回 `TENNIS_VOICE1` 条件预览。确认后，板端再用现有日历接口
读取缓存的实际预约记录。首版支持绿茵、明确的日期和一个整点连续时段。

串口以 `TENNIS_VOICE` 开头的状态可核对录音、上传、条件预览和确认。余场与采集
时间使用 `TENNIS_CAL_STATUS` 检查。 [实时日历运维](../../../docs/tennis-vps-operations.md#7-绿茵实时日历)

## 2026-12-06 实机验收

- 配网后的开发板通过 BOOT 实录「十二月七日，晚上六点到八点」，VPS 返回绿茵、`2026-12-07` 和 `18:00–20:00`。待确认页显示这三项，日历此前的查看时段是 `07:00–08:00`。
- 长按 KEY 后串口记录 `CONFIRMED` 与后续日历 `HTTP 200`。屏幕选中 12/07，显示球拍＋球。`CAP 12/06 00:40:02` 与 VPS 的同日同段记录一致。
- 初版测试中，省略场馆时用当前的绿茵，日期缺失时显示当时的 `SAY A DATE` 提示。说出完整日期后完成上述验收。

### 2026-12-06 相对日期和早晚时段复测

- 录音在松开 BOOT 后保留 176 毫秒尾音，录音上限为 5 秒。VPS 接到音量过低的片段会要求重说。
- 7 条合成音频经 VPS 接口回放均符合预期。明天和周六的四种早晚组合返回对应时段。缺日期、没说早晚、音量过低的录音分别返回日期、时间和重说提示。

| 实机说法 | 屏幕与串口结果 |
| --- | --- |
| 周六晚上六点到八点 | 预览为 `12/12 SAT 18:00–20:00`。预览时，日历仍使用原来的 `07:00–08:00`。 |
| 明天早上七点到八点 | 一次出现 `SAY AGAIN` 和 `DATE`。重说后预览为 `12/07 MON 07:00–08:00`。 |
| 长按 KEY 确认早场 | 串口先记录 `CONFIRMED`，随后日历请求返回 `HTTP 200`。板上选中 12/07 并显示球拍＋球，`CAP 12/06 01:10:48` 与 VPS 一致。 |
