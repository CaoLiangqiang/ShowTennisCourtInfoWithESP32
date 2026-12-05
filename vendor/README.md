# 随仓库保存的依赖

| 目录 | 来源与版本 | 用途 |
| --- | --- | --- |
| `tennis/` | 原私有 Tennis 项目的 `4ed6bb0` | 由私有迁移包解压到这个目录。包含代码、文档、部署模板、测试、回放数据和测试素材。完整上游提交号保存在 `tennis/SOURCE_COMMIT`。 |
| [`arduino/libraries/`](arduino/libraries/) | [微雪 `53d236e`](https://github.com/waveshareteam/ESP32-S3-RLCD-4.2/tree/53d236e9e34da88e90733a863b818aad2f7ced87) | 微雪示例所用的 LVGL 9.3.0 源码、许可证和配套 `lv_conf.h`。Arduino 编译使用此副本。 |

Tennis 快照包含在 VPS 验证过的主窗口尺寸校准和导航截图分区 OCR 修复，以及对应测试。修改集中在 `tennis/wechat_session.py`、`tennis/wechat_screen.py`、`tests/test_wechat_session.py` 和 `tests/test_wechat_screen.py`。刷新快照时，从明确的 Tennis 源提交重新导出，并在运行对应测试后更新 `SOURCE_COMMIT`。
