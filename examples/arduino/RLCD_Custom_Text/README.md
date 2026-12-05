# RLCD 单行文字 Arduino 示例

适用于微雪非触摸版 **ESP32-S3-RLCD-4.2**。示例在 400 × 300 屏幕中央显示一行黑字。

1. 在 Arduino IDE 打开 `RLCD_Custom_Text.ino`，修改 `kDisplayText` 并用 UTF-8 保存。默认文字为 `你好，世界！`。
2. 使用 Arduino-ESP32 **3.3.12**、非触摸版仓库随附的 LVGL **9.3.0** 和板卡配置。Arduino 项目文件夹可设为微雪非触摸版仓库的 `examples/arduino`。 [配置和文档入口](../../../README.md#当前开发板的-arduino-示例)
3. 用 USB 数据线连接开发板，选择实际串口，编译并上传。在环境光下查看居中的文字。串口波特率为 115200。

屏幕驱动和 LVGL 适配文件来自微雪官方 `09_LVGL_V9_Test`，遵循本目录中的 Apache License 2.0。 [微雪原始示例](https://github.com/waveshareteam/ESP32-S3-RLCD-4.2/tree/53d236e9e34da88e90733a863b818aad2f7ced87/examples/arduino/examples/09_LVGL_V9_Test)

字库覆盖 GB2312 一级的 3,755 个汉字、53 个标点及可打印 ASCII，包含全角逗号和感叹号。遇到字库之外的字符时，需要补充字模。字库用 `lv_font_conv` 1.5.3 将 Source Han Sans SC Regular 2.005R 转成 20 像素、1 bpp 的 LVGL 字模。 [字体来源](https://github.com/adobe-fonts/source-han-sans/releases/tag/2.005R) · [字体许可](src/font/SourceHanSansSC-OFL.txt)
