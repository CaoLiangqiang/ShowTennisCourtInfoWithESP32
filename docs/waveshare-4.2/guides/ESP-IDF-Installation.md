# 第1节 安装 ESP-IDF 并搭建开发环境

[官方原页](https://docs.waveshare.net/ESP32-ESP-IDF-Tutorials/ESP-IDF-Installation/) · 本地归档于 2026-12-05 · [补充教程索引](README.md)

> 本节介绍 ESP-IDF 的基础概念，并演示如何在 VS Code 中搭建 ESP32 官方开发框架(ESP-IDF)的开发环境，为后续项目开发奠定基础。

[观看官方视频（需联网）](https://www.bilibili.com/video/BV1Mj98BaEj3/)

<a id="1-什么是-esp-idf"></a>

## 1. 什么是 ESP-IDF？

ESP-IDF (Espressif IoT Development Framework) 是乐鑫官方推出的物联网开发框架，是 ESP32、ESP32-S、ESP32-C、ESP32-H 和 ESP32-P 系列芯片的官方开发框架。

它基于 C/C++ 语言，提供了完整的软件开发工具链，包括编译器、调试器、烧录工具等，让开发者能够充分发挥 ESP32 系列芯片的强大功能。

![ESP-IDF](images/01-ESP-IDF-7733d32f84d26bdeb58ce301ed20ef42-cbaaf4adebde.webp)

官方仓库：[https://github.com/espressif/esp-idf](https://github.com/espressif/esp-idf)

<a id="2-为什么选择-esp-idf"></a>

## 2. 为什么选择 ESP-IDF？

许多开发者通过 Arduino 或 MicroPython 平台入门 ESP32，这些平台非常适合快速原型验证和简单的项目。然而，当需要开发更复杂、更稳定、性能更强的商业级产品时，ESP-IDF 是专业开发的首选。它提供了更深层次的硬件控制、更优的性能表现，以及安全启动和 OTA 固件升级等生产级功能。

**ESP-IDF 的核心优势：**

- **官方优先支持**：作为乐鑫官方核心开发框架，ESP-IDF 拥有最高的维护和适配优先级。新芯片、新功能和新标准（如 Matter）通常会首先在 ESP-IDF 中实现，开发者能够第一时间体验和应用最新技术。
- **内置 FreeRTOS 实时操作系统**：ESP-IDF 集成了 FreeRTOS 内核，支持多任务并发和实时调度。开发者可以轻松创建多个独立任务（如 Wi-Fi 连接、传感器采集、界面刷新等），实现复杂的物联网应用。
- **底层可控性强，功能全面**：ESP-IDF 提供对硬件资源和底层 API 的全面访问，适合需要高级功能、底层优化和复杂项目的开发者。相比 Arduino 等方式，开发者可以灵活配置系统参数、优化性能，并实现更复杂的功能。
- **高性能与组件化架构**：ESP-IDF 支持以“组件”方式组织代码，开发者可通过 ESP Registry 组件管理平台，便捷地查找、集成和维护第三方或官方组件，提升开发效率和项目可维护性。
- **适合量产和商业化产品开发**：ESP-IDF 支持 OTA 升级、安全启动、Flash 加密、分区管理等功能，便于产品的量产部署和后期维护，满足商业化产品对安全性和可维护性的高要求。

<a id="esp-idf-setup"></a>

## 3. 配置 ESP-IDF 开发环境

![ESP-IDF 主要开发方式](images/01-ESP-IDF-Development-Approach-75c4bdc59192514e3fd0b8847b0381c8-97b88eeed4ce.webp)

用 ESP-IDF 开发 ESP32 主要有以下几种方式：

- **ESP-IDF 命令行工具**：通过官方提供的[安装器](https://docs.espressif.com/projects/esp-idf/zh_CN/stable/esp32/get-started/windows-setup.html#esp-idf)或脚本设置命令行环境，使用 `idf.py` 工具进行项目的配置、编译、烧录和监控。搭配任意**文本编辑器**编写代码。
- **Eclipse 插件 (Espressif-IDE)**：基于 Eclipse CDT 的集成开发环境，内置 ESP-IDF 工具链和插件，支持项目创建、编译、烧录、调试、监视等一站式开发体验。适合有一定嵌入式开发经验、习惯使用 Eclipse 的用户。
- **VS Code 扩展**：在 Visual Studio Code 编辑器中安装乐鑫官方 ESP-IDF 扩展，集成了项目管理、编译、烧录、监视、调试等全部功能。支持自动识别 ESP-IDF 及相关工具链。

> **提示**
>
> 我们推荐使用 **VS Code + ESP-IDF 扩展** 的方式开发，这是目前最主流且对新手最友好的方法。

<a id="31-安装-esp-idf-开发环境"></a>

### 3.1 安装 ESP-IDF 开发环境

> **开始之前**
>
> - **适用系统**：本节以 Windows 10/11 为例，Mac/Linux 用户请参考 [**官方说明**](https://docs.espressif.com/projects/esp-idf/zh_CN/latest/esp32/get-started/index.html#get-started-set-up-tools)。
> - **演示版本**：以使用 EIM 安装器离线安装 ESP-IDF v6.0 为例。
> - **若需安装旧版本**：EIM 安装器对旧版 ESP-IDF 的离线安装支持有限，若必须安装非最新版本，请参考 [《使用旧版安装器离线安装 ESP-IDF》](https://docs.waveshare.net/ESP32-ESP-IDF-Tutorials/ESP-IDF-Offline-Installation-Old/)。

1. 前往 [ESP-IDF Installation Manager](https://dl.espressif.com/dl/eim/) 下载 ESP-IDF 安装管理器。这是乐鑫最新推出的跨平台安装工具，下文将演示如何使用其离线安装功能。

   在页面中点击 **Offline Installer** 标签，然后在筛选栏中选择 **Windows** 操作系统和最新的 **v6.0** 稳定版本。

   ![下载 EIM 和整合包](images/01-EIM-Offline-Installation-1-b405dd93a1cd1693fc5c5ff1a6c9570f-ecaac6d76cf7.webp)

   确认选择无误后，点击下载按钮。浏览器将自动同时下载两个文件：一个是 **ESP-IDF 离线整合包(.zst)**，另一个是 **ESP-IDF 安装器(.exe)**。

   ![下载 EIM 和整合包2](images/01-EIM-Offline-Installation-2-6d4d0deb726c3ad89b6f3d3b2dcaabd8-054332ca2bb2.webp)

   请耐心等待两个文件下载完成。
2. 下载完成后，双击运行 **ESP-IDF 安装器(eim-gui-windows-x64.exe)**。

   启动后，可在右上角将界面语言切换为中文。

   ![切换 EIM 语言](images/01-EIM-Offline-Installation-3-d30a11b319437c826c1b90901890a674-d4782e7c953e.webp)

   安装工具会自动检测同一目录下是否存在离线整合包。点击 **从存档安装**。

   ![自动检测整合包](images/01-EIM-Offline-Installation-4-c396d0d6d904e13230bb28bea4d68499-051723a7fe8b.webp)

   接下来，选择安装路径。建议使用默认路径；若需自定义，请确保路径中不包含中文或空格。确认无误后，点击 **开始安装**。

   ![选择安装路径](images/01-EIM-Offline-Installation-5-43662e951e2994f25bea3cebfaac8068-316693e9f912.webp)
3. 当看到如下界面时，表示 ESP-IDF 已安装成功。

   ![安装成功](images/01-EIM-Offline-Installation-6-b222cf89155b68d00d5ed56d177ca12a-6df6f843cc7a.webp)
4. 验证开发环境：

   在桌面找到 **IDF_v6.X_Powershell** 快捷方式，这是一个已配置好环境的专用命令行终端。

   ![验证开发环境](images/embedded-b5f8c1b70936.webp)

   在这个终端中输入 `idf.py --version` 并回车。若能正常显示 ESP-IDF 版本号，说明编译和开发环境已准备就绪。

   ![验证开发环境](images/01-EIM-Offline-Installation-10-776bd1c0a068aaf6b299482604236673-26893f6942cb.webp)
5. 建议同时安装驱动程序。

   关闭当前的安装窗口，然后 **以管理员权限重新运行** ESP-IDF 安装管理器，在 ESP-IDF 版本管理页面，点击 **安装驱动程序**。

   ![以管理员权限重新运行 EIM](images/01-EIM-Offline-Installation-8-7e3c5db9b34d52dd74a564f124459ae1-b9917f02ee63.webp)

   ![用 ESP-IDF 安装管理器安装驱动](images/01-EIM-Offline-Installation-7-cbe0711cd998a7105a9bb1d344469ec7-7710c111fbdf.webp)

<a id="32-安装-visual-studio-code-与-esp-idf-扩展"></a>

### 3.2 安装 Visual Studio Code 与 ESP-IDF 扩展

1. 下载并安装 [Visual Studio Code](https://code.visualstudio.com/)。
2. 安装时建议勾选 **通过 Code 打开操作添加到 Windows 资源管理器文件上下文菜单**,以便快速打开项目文件夹。
3. 在 VS Code 中,点击侧边活动栏中的 ![扩展图标](images/embedded-16f5633fd259.webp) 扩展图标(或使用快捷键 `Ctrl` + `Shift` + `X`)打开 **扩展** 视图。
4. 在搜索框中输入 **ESP-IDF**,找到 [ESP-IDF](https://marketplace.visualstudio.com/items?itemName=espressif.esp-idf-extension) 扩展并点击安装。

   ![在 VS Code 中搜索并安装 ESP-IDF 扩展](images/01-VSCode-Install-ESP-IDF-Extension-84b07446d284efad9a322a9c28d1-018c211de7f2.webp)
5. 当 **ESP-IDF 扩展版本 ≥ 2.0** 时,扩展会自动检测并识别上述步骤中安装的 ESP-IDF 环境,无需手动配置。

<a id="VsCode-ESP-IDF-ToolBar"></a>

## 4. VS Code ESP-IDF 扩展界面概览

打开 ESP-IDF 项目后，ESP-IDF 扩展加载完成时，底部会显示工具栏，如图所示：

![VS Code 用户界面底部工具栏说明](images/01-ESP-IDF-VSCode-Toolbar-78ea9390dc07360ac04cd55ed8c3dfe2-ce6535333a7f.webp)

- **① ESP-IDF 版本**：显示并切换当前项目使用的 ESP-IDF 版本。当项目使用特定版本时，可通过此功能进行切换。
- **② 选择烧录方式**：选择用于烧录项目命令的烧录方法，可选择 DFU、JTAG 或 UART 接口。
- **③ 选择要使用的端口**：选择用于 ESP-IDF 任务（如烧录或监视设备）的串口。
- **④ 设置乐鑫设备目标**：该命令为当前项目设置目标 (IDF_TARGET)，效果等同于 `idf.py set-target`。在此选择对应的芯片型号。
- **⑤ SDK 配置编辑器**：启动 UI 界面进行 ESP-IDF 项目设置。该命令效果等同于 `idf.py menuconfig`。
- **⑥ 彻底清理**：删除当前 ESP-IDF 项目的构建目录。
- **⑦ 构建项目**：使用 `CMake` 和 `Ninja-build` 来构建项目。
- **⑧ 烧录项目**：将当前项目生成的二进制文件烧录至目标设备。
- **⑨ 监视设备**：启动计算机与乐鑫设备之间的串行通信。效果等同于 `idf.py monitor`。
- **⑩ 调试**：启动调试功能。
- **⑪ 构建、烧录和监视**：用于构建项目、将二进制程序写入设备，并启动监视终端，效果类似于 `idf.py build flash monitor`。
- **⑫ 打开 ESP-IDF 终端**：打开终端并激活 IDF_PATH 和 Python 虚拟环境。

<a id="5-安装-cc-语言扩展"></a>

## 5. 安装 C/C++ 语言扩展

对于代码导航和 C/C++ 语法高亮，推荐使用 [Microsoft C/C++ 扩展](https://marketplace.visualstudio.com/items?itemName=ms-vscode.cpptools)。

1. 在 VS Code 中，通过点击 VS Code 侧边活动栏中的 ![扩展图标](images/embedded-16f5633fd259.webp) (或使用快捷键 `Ctrl` + `Shift` + `X`) 来打开 **扩展** 视图。
2. 然后，搜索 [C/C++ Extension Pack](https://marketplace.visualstudio.com/items?itemName=ms-vscode.cpptools-extension-pack) 扩展并安装。

   ![在 VS Code 中搜索并安装 C/C++ 扩展](images/01-VSCode-Install-C-Extension-85cdc9e8e98a67d39a25e1adcb8363b1-12998b8c4c62.webp)

<a id="6-附录核心工具链概览"></a>

## 6. 附录：核心工具链概览

ESP-IDF 的开发流程背后，是由一系列工具支撑的。这里做个简单介绍，让你有个初步印象：

- **`idf.py`**

  ESP-IDF 的顶层命令行工具。它为开发者提供了一个统一、便捷的接口，封装了底层的构建系统（CMake）、编译工具（Ninja）、烧录工具（esptool.py）和调试工具。

  常用命令预览：

  - 创建新项目： `idf.py create-project <project name>`
  - 选择目标芯片： `idf.py set-target <target>`
  - 启动图形配置工具： `idf.py menuconfig`
  - 构建项目： `idf.py build`
  - 烧录项目： `idf.py flash`
- **Kconfig / menuconfig**

  源自 Linux 内核的组件配置系统。ESP-IDF 使用 Kconfig 机制来管理项目中大量的可配置选项。开发者通过运行 `idf.py menuconfig` 命令，可以启动一个基于文本的用户界面（TUI），在其中启用或禁用特定组件、配置网络参数、调整日志等级等。所有配置项最终会保存在项目根目录下的 `sdkconfig` 文件中，并以宏定义的形式在编译时提供给源代码使用。
- **[CMake](https://cmake.org/)**

  一个开源的、跨平台的自动化构建系统。在 ESP-IDF 中，它负责解析项目中的 `CMakeLists.txt` 文件，管理源代码、组件依赖关系、编译器选项和链接器脚本，最终生成特定构建工具（如 Ninja）所需的构建指令。
- **[Ninja](https://ninja-build.org/)**

  一个专注于速度的小型构建系统。在 ESP-IDF 中，CMake 在配置阶段生成构建规则后，默认由 Ninja 来高效地执行这些规则。Ninja 的主要优势在于其极快的增量构建速度，它能精确判断哪些文件自上次编译后发生了更改，并只重新编译这些文件，从而显著缩短开发周期中的编译时间。
- **[esptool.py](https://github.com/espressif/esptool/#readme)**

  与乐鑫芯片 ROM Bootloader 通信的 Python 工具。它的核心功能包括：将编译生成的固件二进制文件（`.bin`）烧录到芯片的 Flash 中、读取芯片信息（如 MAC 地址）、擦除 Flash 以及进行其他低级别的 Flash 读写操作。`idf.py flash` 命令在底层就是调用了 `esptool.py` 来完成实际的烧录任务。

<a id="7-参考链接"></a>

## 7. 参考链接

- [ESP-IDF 编程指南](https://docs.espressif.com/projects/esp-idf/zh_CN/v6.0/esp32s3/get-started/index.html)
- [ESP-IDF VS Code 扩展文档](https://docs.espressif.com/projects/vscode-esp-idf-extension/zh_CN/latest/index.html)
- [ESP 技术百科](https://docs.espressif.com/projects/esp-techpedia/zh_CN/latest/index.html)
- [ESP DevCon23 初学者指南：主要概念和资源](https://www.bilibili.com/video/BV1114y1r7du/)
