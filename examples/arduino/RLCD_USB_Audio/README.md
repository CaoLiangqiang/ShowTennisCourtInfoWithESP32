# RLCD USB 录音

适用于微雪非触摸版 **ESP32-S3-RLCD-4.2**。Arduino 草图使用板载双麦克风录制 3 秒，把 PCM 经 USB 串口发到 Mac，由接收脚本保存为立体声 WAV。音频为 16 kHz、16 位。

1. 在 Arduino IDE 打开 [RLCD_USB_Audio.ino](RLCD_USB_Audio.ino)，使用 Arduino-ESP32 3.3.12 和 [非触摸版板卡配置](../../../README.md#当前开发板的-arduino-示例)。
2. 选中实际 USB 串口并上传，关闭 Arduino 串口监视器，给接收脚本留出串口。
3. 在项目根目录运行下面的命令。脚本触发录音后，面对板上的麦克风说话。端口名按实际连接填写。

```sh
python3 examples/arduino/RLCD_USB_Audio/receive_wav.py /dev/cu.usbmodem1101 recordings/rlcd_usb_audio.wav
```

遇到同名文件时请改用新文件名。收到 WAV 后，可在 Finder 中用 QuickTime Player 打开，声音从 Mac 的音频输出设备播放。

录音链路沿用微雪 `07_Audio_Test` 的板级 I²C 和音频编解码驱动。 [微雪原始示例](../../../upstream/ESP32-S3-RLCD-4.2/examples/arduino/examples/07_Audio_Test/README_ZH.md)

首次实机验证用 Mac 播放三个短音，通过板载麦克风实录。已在接收的 WAV 中检出三个音，并在 Mac 完整播放。 [实录 WAV](../../../recordings/rlcd_usb_audio.wav)
