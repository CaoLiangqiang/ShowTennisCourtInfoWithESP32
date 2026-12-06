# 网球余场直连屏：VPS 迁移与运维手册

开发板通过 2.4 GHz Wi-Fi 访问 VPS 的认证 HTTPS 接口，获取余场和微信登录状态。
采集使用操作员在官方 Linux 微信客户端中已登录的私有桌面。

适用对象是已有 `tennis-monitor.service` 和 `tennis-wechat-2g.service` 的 VPS，或
持有私有迁移包、按受控源码重建同一套服务的操作员。文中的示例账户是 Ubuntu 22.04 上的
`ubuntu`，但所有路径均应替换为实际部署账户的绝对路径。

## 1. 边界、组件与文件

数据路径如下。显示服务读取原子更新的快照文件。微信需要重新登录时，服务用官方
Linux 微信窗口中的当前登录码响应设备请求。Nginx 转发该 HTTPS 请求到本机回环端口。

```text
官方 Linux 微信（本人已登录的私有 X11 桌面）
  └─ tennis-monitor.service
       └─ collect_calendar.py（OCR 临时文件在 /dev/shm）
            └─ ~/.local/state/tennis-direct/calendar-grids.json
                 └─ tennis-display-direct.service（127.0.0.1:8766）
                      └─ 已启用 TLS 的 Nginx
                           └─ https://<public-host>/tennis-display/v1/snapshot
                                └─ ESP32-S3-RLCD-4.2
```

| 项目 | 作用 | 是否可进 Git |
| --- | --- | --- |
| `vendor/tennis/` | 私有迁移包解出的完整 Tennis 源码快照；用于重建、审查 Green 修复和核对来源身份 | 不可以；上游仓库为私有，目录必须被 Git 忽略 |
| `~/tennis` | 实际 `tennis-monitor` 运行目录；采集脚本必须复用它的 `.venv` 和该服务的环境 | 不要复制其私有状态到 Git |
| `~/.config/tennis/`、微信私有桌面目录、SQLite | 已授权登录、会话配置和运行数据 | 不可以 |
| `~/.local/state/tennis-direct/device.token` | 屏幕的只读 Bearer 令牌，文件权限必须为 `0600` | 不可以 |
| `~/.local/state/tennis-direct/snapshot.json` | 最新安全的六行显示文本 | 不提交；状态文件 |
| `~/.local/state/tennis-direct/calendar.json`、`calendar-grids.json` | 日历观察及可核实的预约网格 | 不提交；状态文件 |
| `deploy/tennis-display/` | 无凭据的 service、timer、Nginx location 和环境变量样例 | 可以 |
| `deploy/tennis-display/access/` | 可提交的 `ssh_config.example`、`endpoint.txt.example` 等无真实元数据样例 | 可以；不得替换为真实地址、主机指纹或证书 |
| `.local/vps-access/` | 从私有 sidecar 解出的实际 SSH 配置、已钉扎主机公钥、公开 TLS 证书及 endpoint | 不可以；必须被 Git 忽略，禁止转发或打包提交 |

`collect_green.py --project` 不是随意选择源码目录：它会从正在运行的
`tennis-monitor.service` 进程读取受控环境，再调用该 `--project/.venv/bin/python`。
因此在已有 VPS 上，`TENNIS_MONITOR_PROJECT` 必须是该 monitor 真正运行的目录；
不要把它误指向显示仓库的 `vendor/tennis`。

## 2. 先判断：接管现有 VPS 还是重建

### 接管已存在的 VPS（优先）

1. 从受信渠道取得主机指纹，和私有 sidecar 解出后的
   `.local/vps-access/known_hosts` 中的 ED25519 公钥指纹逐字核对。
   第一次连接前如有不一致，先通过云厂商控制台或既有管理员确认；不要用
   `ssh-keyscan` 把网络返回值当作身份验证，也不要用 `StrictHostKeyChecking=no`。
2. 在仓库根目录使用私有 `.local/vps-access/ssh_config`。它只允许已钉扎的主机
   密钥；认证仍使用操作员自己的 SSH 凭据。确认身份后只做读取检查：

   ```sh
   ssh -F .local/vps-access/ssh_config tennis-vps \
     'systemctl --user status tennis-monitor.service tennis-wechat-2g.service --no-pager; \
      systemctl --user show tennis-monitor.service -p MainPID --value; \
      systemctl --user cat tennis-monitor.service'
   ```

   预期看到 monitor 有有效 PID、运行账户有自己的 user systemd 会话，且其
   `WorkingDirectory` 与计划写入 `TENNIS_MONITOR_PROJECT` 的目录一致。服务正常
   不等于当前有余场；没有新鲜快照时 HTTP 503 是安全的失败状态。
3. 已有主机的公开 HTTPS 端点和公开证书分别在私有
   `.local/vps-access/endpoint.txt` 与 `.local/vps-access/certificate.pem`。先验证
   hostname 和链路，不要跳过证书校验：

   ```sh
   endpoint=$(tr -d '\r\n' < .local/vps-access/endpoint.txt)
   host=${endpoint#https://}
   host=${host%%/*}
   openssl s_client -connect "${host}:443" -servername "$host" \
     -CAfile .local/vps-access/certificate.pem -verify_return_error </dev/null
   unset endpoint host
   ```

   若端点使用非 443 端口，按 URL 的实际主机和端口调整上面命令。sidecar 中的
   `certificate.pem` 必须是能验证该端点的公开信任链/锚；不能以 `-k`、
   `setInsecure()` 或未校验的叶证书替代它。

### 用 macOS 钥匙串登录 VPS

这台 Mac 配置完成后可在任意目录运行以下命令。

```sh
ssh tennis-vps
```

换一台 Mac 时，为它单独生成一把 Ed25519 密钥。按终端提示为私钥设置口令，用
macOS 自带的 `ssh-add` 把口令存进登录钥匙串。将 `.pub` 公钥行登记到 VPS 目标
账户的 `~/.ssh/authorized_keys`。首次登记可沿用上面的已验证 SSH 配置和已有登录权限。

```sh
/usr/bin/ssh-keygen -t ed25519 -a 64 -C tennis-vps-mac -f ~/.ssh/id_ed25519_tennis_vps
/usr/bin/ssh-add --apple-use-keychain ~/.ssh/id_ed25519_tennis_vps
```

把经核对的主机公钥保存在 Mac 的 `~/.ssh/known_hosts_tennis_vps`，保留其中的
`tennis-vps` 主机别名。在 `~/.ssh/config` 写入下列配置，把地址和账户换成现有
部署的值。私钥留在 Mac 的 `~/.ssh`，使用 `0600` 权限；登录口令由钥匙串保管。

```sshconfig
Host tennis-vps
    HostName <vps-host>
    User <vps-user>
    HostKeyAlias tennis-vps
    UserKnownHostsFile ~/.ssh/known_hosts_tennis_vps
    StrictHostKeyChecking yes
    IdentityFile ~/.ssh/id_ed25519_tennis_vps
    IdentitiesOnly yes
    AddKeysToAgent yes
    UseKeychain yes
    PreferredAuthentications publickey
    PasswordAuthentication no
    KbdInteractiveAuthentication no
```

用下面的命令发起一条新连接。认证成功会返回 `TENNIS_VPS_OK`。

```sh
/usr/bin/ssh -S none -o BatchMode=yes tennis-vps 'printf "%s\n" TENNIS_VPS_OK'
```

2026-12-06 在 Mac 上分别用初始无身份的临时 SSH agent 和禁用 agent 的新连接
完成验证。两次均通过公钥认证，证明系统能从钥匙串解锁加密私钥，无需输入 VPS 密码。

### 从头重建

本仓库的公开 clone 不包含 Tennis server 源码，也不能从这里下载私有上游。先取得
私有迁移 ZIP（其中含完整的 `vendor/tennis/` 与保留的本地 Green 修复）或已有私有
上游 checkout；在隔离环境中以该副本的来源标识、提交或随附说明核验版本，并运行
其测试/配置检查。随后把它部署为实际 monitor 目录（例如 `~/tennis`），建立
`.venv`，再按该源码随附的 VPS 文档安装 monitor、私有 X11 桌面和官方 Linux 微信。
不要从本仓库或备份恢复别人的微信令牌、cookie、二维码、Xauthority、SQLite 或
登录目录。

重建的最低外部条件如下：

- Ubuntu 22.04 x86-64 或经重新验证的等价 Linux；为 monitor 保留足够内存，原
  2 GB 实例的微信/OCR 组合需要单独复测。
- 官方 Linux 微信、Xvfb、Openbox、D-Bus、X11 工具、ImageMagick 与 Tesseract，且
  `chi_sim` 和 `eng` 语言数据可用。
- 仅本人可见的官方客户端查看路径（例如绑定到 loopback 后经 SSH 隧道访问）。由
  账号本人在官方客户端扫码和确认登录；不要截存二维码、共享屏幕录像或尝试 API/
  cookie/协议绕过。
- 2.4 GHz WPA/WPA2 Wi-Fi（SSID 1–32 字节；密码 8–63 个可打印 ASCII 字符）、能从
  开发板访问的公共 HTTPS 域名，以及可验证的公开 CA 证书。

新 VPS 上先运行 `tesseract --list-langs`，找到实际的语言数据目录。采集程序从
`tennis-monitor.service` 的环境读取 `TESSDATA_PREFIX`，并把该目录的模型和 TSV 配置复制到
`/dev/shm`。在部署账户的 `~/.config/tennis/collector.env` 增加 `TESSDATA_PREFIX`，值使用该目录的绝对路径。
启动 monitor 前，确认 `chi_sim.traineddata`、`eng.traineddata` 和 `configs/tsv` 均可读。
沿用私有解包装环境的 VPS 还需要保留原 monitor 的 `PATH`、`LD_LIBRARY_PATH`、`MAGICK_CODER_MODULE_PATH`
和 `MAGICK_CONFIGURE_PATH`，以及专用桌面的 `DISPLAY` 和 `XAUTHORITY`。

Green 选场配置应基于已验证的窗口尺寸和可见 UI。当前规范的
`navigation.ocr_regions` 为：

```json
[[44, 20, 147, 60], [0, 295, 290, 100], [130, 397, 204, 82], [0, 528, 410, 137]]
```

它只能放在实际部署账户的私有 `wechat-green-410.json` 中；替换窗口、字体、微信
版本或场馆页面后都要重新验证坐标和 OCR，不能凭旧坐标假设仍然正确。

## 3. 安装显示侧服务

以下步骤不改动已有 `tennis-monitor` 或微信服务。假设显示仓库已受控地放在
`$HOME/tennis-display`；若不同，环境文件中的路径必须全部改为绝对路径。

```sh
display_root="$HOME/tennis-display"
cfg="$HOME/.config/tennis-display"
state="$HOME/.local/state/tennis-direct"

umask 077
install -d -m 700 "$cfg" "$state" "$HOME/.config/systemd/user"
install -m 600 "$display_root/deploy/tennis-display/display.env.example" "$cfg/display.env"
install -m 644 "$display_root/deploy/tennis-display/tennis-display-direct.service" \
  "$display_root/deploy/tennis-display/tennis-display-green-collect.service" \
  "$display_root/deploy/tennis-display/tennis-display-green-collect.timer" \
  "$HOME/.config/systemd/user/"
```

编辑 `$cfg/display.env`，写入真实绝对路径。`EnvironmentFile` **不展开** `$HOME`、
`~` 或其他 shell 变量。该文件不存凭据，仍保持 `0600`，以免后续加入私有设置时
意外泄露。

```ini
TENNIS_DISPLAY_ROOT=/home/ubuntu/tennis-display
TENNIS_MONITOR_PROJECT=/home/ubuntu/tennis
TENNIS_DISPLAY_STATE_DIR=/home/ubuntu/.local/state/tennis-direct
```

首次安装时在服务器本地生成只读设备令牌。已有令牌应继续使用。新建过程
把令牌直接写入私有文件，板端配网工具经 SSH 读取该文件。

```sh
umask 077
if [ ! -e "$state/device.token" ]; then
  (set -C; openssl rand -hex 32 > "$state/device.token")
fi
test -s "$state/device.token"
chmod 600 "$state/device.token"
```

安装并启动服务。直连服务持续监听 `127.0.0.1:8766`；采集 job 运行至多 185 秒，
timer 每 25 分钟触发一次。`Restart=on-failure` 只作用于常驻快照服务，失败的
oneshot 采集会在下一个 timer 周期重试。

```sh
systemctl --user daemon-reload
systemctl --user enable --now tennis-display-direct.service
systemctl --user enable --now tennis-display-green-collect.timer
systemctl --user start tennis-display-green-collect.service
systemctl --user status tennis-display-direct.service tennis-display-green-collect.service --no-pager
systemctl --user list-timers tennis-display-green-collect.timer --all
```

如需在 SSH 退出后保持用户服务，按主机策略启用并核验 linger：

```sh
loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger
```

## 4. 接入已有 Nginx 和验证 HTTPS

将 `deploy/tennis-display/nginx-tennis-display.conf` 的 **单个 location** 人工审阅后
并入现有、已启用 TLS 的 server block。它只代理：

```text
/tennis-display/v1/snapshot  ->  http://127.0.0.1:8766/v1/snapshot
```

不要新建裸 HTTP server block，不要让 Python 服务监听 `0.0.0.0`，不要删除或替换
现有站点的证书设置。此前面板管理的 vhost 目录只是旧部署位置，不是可移植约定；
先在当前主机确认活动的 Nginx 配置来源，再执行其常规的 `nginx -t` 和 reload 流程。
Bearer header 必须原样转发，Nginx access/error 日志不得记录 Authorization 值。

下面 Python 健康检查从令牌文件读取值、只输出 HTTP 状态和响应字节数，不会打印
令牌或快照正文。先针对回环地址运行；成功后把 `url` 改为已验证的公开 HTTPS
端点并使用相同检查。

```sh
TENNIS_DISPLAY_STATE_DIR="$state" /usr/bin/python3 - <<'PY'
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

state = Path(os.environ["TENNIS_DISPLAY_STATE_DIR"])
token = (state / "device.token").read_text(encoding="ascii").strip()
request = Request(
    "http://127.0.0.1:8766/v1/snapshot",
    headers={"Authorization": f"Bearer {token}"},
)
try:
    with urlopen(request, timeout=12) as response:
        body = response.read(900)
        print(f"HTTP {response.status}; {len(body)} bytes")
except HTTPError as error:
    print(f"HTTP {error.code} (fresh snapshot may not yet be available)")
PY
unset TENNIS_DISPLAY_STATE_DIR
```

`200` 代表响应恰好是新鲜、校验通过的六行文本；`401` 表示令牌链路不匹配；`503`
表示没有合格的新鲜快照，应先检查采集，而不是降低新鲜度或移除认证。端点不应响应
POST；未经 Bearer 的 GET 应返回 `401`。

## 5. 为开发板首次配网或换服务器

已钉扎现有 VPS 的日常换板/首次配网，直接在开发电脑的显示仓库根目录运行：

```sh
./tools/tennis/provision-existing-vps.sh /dev/cu.usbmodemREPLACE_ME
```

脚本默认使用 `.local/vps-access/ssh_config` 和 `known_hosts`（或由
`TENNIS_VPS_ACCESS_DIR` 指向的同类私有目录）进行认证后 SSH，把远端
`device.token` 定向写入一个本机 `0700` 临时目录、设为 `0600`，调用
`examples/arduino/Tennis_RLCD_Direct/tools/provision.py`，最后删除临时文件。它不打印
令牌。按脚本提示输入本地 2.4 GHz Wi-Fi 的 SSID 和密码；密码不会回显。

`provision.py` 只接受 HTTPS endpoint、16–128 字符的设备令牌和 PEM 证书。它经 USB
以 115200 波特率写入配置，收到 `TENNIS_ACK CONFIG` 才算完成。固件把配置保存在
开发板自己的 Preferences 中；重新配网会覆盖板上的旧配置。烧录的是
`examples/arduino/Tennis_RLCD_Direct/Tennis_RLCD_Direct.ino`，板卡和 Arduino 设置见
仓库根 `README.md`。

验证时屏幕应依次显示连接 Wi-Fi、连接服务器，随后显示六行余场文本；网络或服务
不可用时应显示“余场数据未取得”，而不是旧的、不确定时效的库存。不要为方便测试
把 CA 验证关闭。

## 微信掉线后从屏幕恢复登录

VPS 的登录恢复模式使用 `zbarimg` 与 `qrencode`。在 Ubuntu 部署机上安装 `zbar-tools`
和 `qrencode`，将显示服务配置中的 `TENNIS_DISPLAY_WECHAT_RECOVERY` 设为 `1`，再重启
`tennis-display-direct.service`。直接运行 `serve_snapshot.py` 的现有服务使用等效的
`--wechat-recovery` 参数。Nginx 转发原有 `Authorization` 和 `X-Tennis-Display` 请求头，
HTTPS 路径、首次配网和板端凭据沿用原设置。[ZBar 解码工具文档](https://github.com/ZBar/ZBar/blob/master/doc/ref/zbarimg.xml)

1. VPS 在专用桌面上识别“已退出”提示与 `Switch Account`，自动进入官方扫码页。自动点击只适用于本次校验的英文提示、控件位置和窗口尺寸。若客户端界面改动后停在等待页，用私有桌面查看器核对官方微信当前界面。
2. 开发板显示已验证的官方二维码。用手机微信扫一扫，并在手机上确认。
3. VPS 识别到微信主窗口后，开发板清除二维码并显示“等待采集”。服务器启动新一轮绿茵采集，收到登录后的新快照时自动返回余场页。
4. 每次验证到官方登录二维码后，设备获得 12 秒显示期限。继续识别到官方二维码时自动续期。二维码消失、连接中断或窗口身份无法确认时，设备清除二维码。

真实二维码只在 VPS 和已认证开发板的内存里处理，HTTPS 响应标为 `no-store`。开发板通过 Wi-Fi 直接读取 VPS，日常扫码恢复登录时仅需开发板和手机。VPS 服务维护继续使用操作员自己的 SSH 凭据。

### 2026-12-05 部署后实机复测

使用部署版本 `a705b12` 和非触摸版 ESP32-S3-RLCD-4.2。操作者在手机微信退出 VPS 对应的 Linux 会话，并扫描开发板自动显示的二维码。VPS 自动处理登录恢复和重新采集，开发板通过 Wi-Fi 和 HTTPS 直连 VPS。Mac 仅通过 USB 串口读取 `TENNIS_INFO` 状态作验收记录。

| 板端观测时间（北京时间） | 串口状态 | 实测结果 |
| --- | --- | --- |
| 16:35:27 | `DATA_OK` | 测试前处于余场页。 |
| 16:37:07 | `WAIT_LOGIN` | 手机端退出 VPS 微信后，开发板进入等待登录状态。 |
| 16:37:15 | `QR` | 开发板自动显示官方微信登录二维码。 |
| 16:37:32 | `WAIT_STOCK` | 手机扫码确认后，开发板已清除二维码并等待新一轮采集。 |
| 16:39:36 | `DATA_OK` | 开发板收到新快照并自动返回余场页，操作者现场确认。 |

本次从板端进入「等待采集」到返回余场页用时 2 分 04 秒。

## 6. 日常检查、故障定位与迁移回退

```sh
systemctl --user status tennis-monitor.service tennis-wechat-2g.service \
  tennis-display-direct.service tennis-display-green-collect.service --no-pager
systemctl --user list-timers tennis-display-green-collect.timer --all
journalctl --user -u tennis-display-green-collect.service -u tennis-display-direct.service -n 80 --no-pager
stat -c '%a %U %n' "$state/device.token" "$state/snapshot.json"
```

常见判断顺序：

1. `tennis-monitor` 不活跃或其 `MainPID` 为 0：先恢复官方微信私有桌面和 monitor；
   不要让显示服务自己尝试登录微信。
2. 采集服务超时或报 Tesseract/窗口错误：确认官方客户端仍由本人登录、窗口尺寸和
   私有 Green 配置经过校准、`chi_sim+eng` 数据可读，以及 `/dev/shm` 可用。不要用
   历史截图伪装实时结果。
3. 采集成功但端点 503：检查 `snapshot.json` 的权限、内容和采集时间；服务只接受
   35 分钟内、恰好六行且小于 900 字节的快照。
4. 本机 200、公开端点失败：检查 Nginx 的精确 location、header 转发、TLS hostname
   和防火墙；不要把 8766 暴露到公网。
5. 板端失败、电脑 HTTPS 成功：再次核验板端保存的 endpoint、公共 CA 文件和 Wi-Fi
   为 2.4 GHz；用 USB 配网脚本重新下发，不要从串口日志或截图抄录令牌。

迁移前先保留旧主机运行，记录其公开 endpoint、TLS 验证结果和服务状态；在新主机
完成 monitor、快照、Nginx 和一块测试板的验收后，再让 DNS/反向代理切流。令牌怀疑
泄露时，在服务器上原子替换 `device.token`、重启直连服务，并通过受信 SSH 重新配
所有板；旧令牌失效前不要声称回收已完成。关闭显示服务可用：

```sh
systemctl --user disable --now tennis-display-green-collect.timer tennis-display-direct.service
```

这会停止显示侧，不会删除微信、monitor、数据库或任何私有登录状态。需要恢复时，
重新启用 timer 和 direct service；如已删除状态目录，必须先重新创建令牌并重新配板。

## 7. 绿茵实时日历

在显示服务环境文件中设为 `TENNIS_DISPLAY_CALENDAR=1` 和 `TENNIS_DISPLAY_WECHAT_RECOVERY=1`，并使用本仓库的 `run-direct.sh`、`run-green-collect.sh` 和对应 systemd 单元。日历 API 可用 `serve_snapshot.py --calendar` 指向与 `snapshot.json` 同目录的 `calendar.json`。Nginx 转发 `X-Tennis-Display` 和 `X-Tennis-Calendar`，对外仍使用现有的 HTTPS 快照路径和设备凭据。 [反向代理示例](../deploy/tennis-display/nginx-tennis-display.conf)

`collect_calendar.py` 调用 Tennis 的现有只读采集器，从上海当地今天查到第二个周日。每次进入场馆后最多查两个连续日期，把可核实的预约格逐日写入同目录的 `calendar-grids.json`。请求 `X-Tennis-Calendar: 2,18,20` 会按同一天内 `18:00–20:00` 的区间生成 `TENNIS_CAL2`，其他区间也使用同一份缓存。`X-Tennis-Calendar: 1` 和次日早场六行快照继续提供给旧终端。日期已过、时段已开始或采集过期的结果会撤下，尚未采到的日期保留空格。

迁移 VPS 时，用私有迁移包里的 Green 采集器和 410×776 示例配置。校准日期栏后，在部署配置里启用 `navigation.date_scroll.enabled`。当前窗口使用日期栏内的 `[205, 590]` 作为滚动点，单次找日期最多滚动 12 次。`navigation.return_title_ocr_rect` 用于在翻页后复核场馆名，日期点击前仍会复核场馆地址。首帧整图 OCR 漏读场馆名时，采集器会重新核对同一帧的标题区域，同时独立校验网格日期。

`Tennis_RLCD_Direct` 一次监控一个当天内的连续时段，起止时间按整点设置，结束时间
最晚为 `24:00`。串口命令 `TENNIS_CAL_STATUS` 可核对设置页的草稿时间，或日历页
的已保存时段、所选日期、图标状态和 `CAP` 时间。

| 页面 | 短按 KEY | 长按 KEY 约 0.7 秒 |
| --- | --- | --- |
| `CAL` | 选中下一天，最后一天之后回到今天。 | 打开选中日期的场地详情。 |
| `DETAIL` | 翻到下一片场的时段表，随后到 `NEAR` 和 `SET TIME`。 | 返回日历。选中 `NEAR` 或 `SET TIME` 时打开对应页面。 |
| `NEAR` | 重新读取同一天、同时段的缓存。 | 返回日历。 |
| `START` | 开始时间加一小时。 | 确认开始时间，进入结束时间设置。 |
| `END` | 在开始时间之后调整结束时间。 | 保存并返回日历。 |

### 选中日期的场地详情

详情按一片场一页展示。`OUT 01` 对应室外 01 号场。每页从 `10:00` 到 `22:00` 排列 12 个一小时时段，按从左到右、从上到下的顺序阅读。

| 第 1 列 | 第 2 列 | 第 3 列 |
| --- | --- | --- |
| 10:00–11:00 | 11:00–12:00 | 12:00–13:00 |
| 13:00–14:00 | 14:00–15:00 | 15:00–16:00 |
| 16:00–17:00 | 17:00–18:00 | 18:00–19:00 |
| 19:00–20:00 | 20:00–21:00 | 21:00–22:00 |

页头显示选中时段和 `CAP` 采集时间。选中时段与表格重叠的格子用黑底白字和粗边框标出，包括状态尚未核实的格子。`CNY/H` 表示已核实的每小时价格，`OK` 表示可订且价格待核实，`X` 表示该小时已确认不可订，`--` 表示没有可用观察。

固件用 `X-Tennis-Calendar: 4,YYYY-MM-DD,HH,HH` 从同一 HTTPS 地址读取 `TENNIS_DAY1`。响应复用该日期的预约网格，每片场返回按 00–23 时排列的记录。固件按 `10:00–22:00` 取用，并用请求时段定位高亮。

部署时更新采集和显示服务。新版采集器在 `calendar-grids.json` 中保留已核实的价格。板端串口命令 `TENNIS_DETAIL_STATUS` 可核对日期、高亮区间、当前场地、完整采集时间，以及各场地按小时排列的价格（分）与状态。

#### 2026-12-06 场地详情实机对照

用绿茵 12/07 的现场数据验收，`CAP` 为北京时间 `12/06 01:46:33`。此次有证据的时段为 `06:00–12:00`，三列版显示其中的 `10:00–11:00`、`11:00–12:00` 两格价格，12:00 以后的未核实小时显示 `--`。

| 场地 | `10:00–11:00` | `11:00–12:00` |
| --- | ---: | ---: |
| 室外 01 | 100 元 | 100 元 |
| 室外 02 | 100 元 | 100 元 |
| 室外 03 | 80 元 | 80 元 |

VPS 原始网格、HTTPS 详情响应和板端的 72 个小时字段逐项一致，采集时间和选中区间也一致。早期详情版实机已验证长按进入、短按翻场及长按返回后保留日期。三列版实机核对了三列四行的排版、首格 `10:00–11:00` 和末格 `21:00–22:00`。

实机当时选中 `07:00–08:00`，表内无高亮。用同一份 VPS 数据渲染复核时，`09:00–11:00` 只高亮 `10:00–11:00`，`10:00–12:00` 高亮首行前两格，`20:00–22:00` 高亮最后两格。

### 2026-12-06 实机验收

- 单时段日历首版的接口已部署，Arduino 固件已烧录并通过回读校验。当时实机确认短按移动日期，长按进入时间设置，保存后回到 `CAL`。
- 开发板保存 `18:00–20:00`，硬重启后自动恢复同一时段，并经 Wi-Fi 直连 VPS 重新取得余场。
- 本轮 `TENNIS_CAL2` 通过公开 HTTPS 接口返回 4 条记录，与重启后的板端串口状态和 `CAP` 逐项一致。每条都确认有同一片场地覆盖整个时段。

| 场地日期 | 界面图标 | `CAP`（北京时间） |
| --- | --- | --- |
| 12/07 | 球拍＋球 | 12/06 00:09:04 |
| 12/08 | 球拍＋球 | 12/06 00:09:49 |
| 12/09 | 球拍＋球 | 12/06 00:10:19 |
| 12/10 | 球拍＋球 | 12/06 00:11:22 |

12/06 和 12/11–12/13 本轮缺少可核实的预约记录，格子只显示日期。

## 8. 语音查询 VPS 部署

语音原型复用上面的认证 HTTPS 入口。确认日历与微信恢复服务能正常启动后，在 VPS 部署账号下准备独立的识别环境。已验证环境为 Linux x86‑64、Python 3.10 与 `sherpa-onnx` 1.13.8。以下命令使用系统的 `python3 -m pip` 安装到指定的虚拟环境目录。模型文件采用已实测的发布者仓库修订，下载后按清单核验。 [模型来源](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23/tree/204ad334e2e683fd295359930cc16fc0432a23ac)

```sh
(
  set -eu
  umask 077
  voice_root="$HOME/.local/state/tennis-direct/voice-asr"
  install -d -m 700 "$voice_root"
  voice_install=$(mktemp -d "$voice_root/install.XXXXXXXX")
  python3 -m venv --without-pip "$voice_install/venv"
  voice_python="$voice_install/venv/bin/python"
  target=$("$voice_python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
  python3 -m pip install --only-binary=:all: --target "$target" \
    'sherpa-onnx==1.13.8' 'sherpa-onnx-core==1.13.8'
  "$voice_python" -c 'import sherpa_onnx'

  voice_model="$voice_install/model"
  mkdir "$voice_model"
  cd "$voice_model"
  model_base=https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23/resolve/204ad334e2e683fd295359930cc16fc0432a23ac
  for model_file in tokens.txt decoder-epoch-99-avg-1.onnx \
      encoder-epoch-99-avg-1.int8.onnx joiner-epoch-99-avg-1.int8.onnx; do
    curl --fail --location --retry 2 --output "$model_file" "$model_base/$model_file"
  done
  sha256sum -c <<'SHA256'
8b294db9045d6e5f94647f4c1eec1af4da143a75053c399611444b378ff966ac  tokens.txt
5ee0f03a2768ff1d5c83ef3a493243c7935d316cd41280037b14783a3467cc78  decoder-epoch-99-avg-1.onnx
1c556ea57cec304e55ec4b72e52c1cc098bb01476ed7d90f3de939fe126487b1  encoder-epoch-99-avg-1.int8.onnx
a7cf9d82757bdcf786059454495a9ca95e4bd7347f72473fc08d794475c36169  joiner-epoch-99-avg-1.int8.onnx
SHA256
  printf 'TENNIS_DISPLAY_VOICE_PYTHON=%s\n' "$voice_python"
  printf 'TENNIS_DISPLAY_VOICE_MODEL=%s\n' "$voice_model"
)
```

如果 VPS 下载较慢，可以从可信镜像获取同版本的 wheel 和模型文件，或从管理机经 SSH 上传。启用前按同一份模型 SHA-256 清单核验文件。

将本仓库的新版显示服务部署到 VPS。若 `ExecStart` 使用 `run-direct.sh`，把输出的两项写入 `~/.config/tennis-display/display.env`。若现有 systemd drop-in 直接运行 `serve_snapshot.py`，更新其脚本路径，并把这两个值传给 `--voice-python` 和 `--voice-model`，同时保留该部署的快照、日历和微信恢复参数。可用 `systemctl --user cat tennis-display-direct.service` 查看实际启动配置。

同步 [反向代理示例](../deploy/tennis-display/nginx-tennis-display.conf) 中的 `X-Tennis-Voice` 请求头转发。HTTPS 入口的同一路径接收语音 `POST` 和日历 `GET`。校验并重载反向代理配置后，让 systemd 重新读取单元并重启显示服务。

```sh
systemctl --user daemon-reload
systemctl --user restart tennis-display-direct.service
systemctl --user is-active tennis-display-direct.service
```

从 VPS 本机发一秒钟合成静音检查接口。若状态目录有改动，先将 `TENNIS_DISPLAY_STATE_DIR` 设置为实际路径。成功响应为 `TENNIS_VOICE1` 和 `ERROR,NO_SPEECH` 两行。

```sh
python3 - <<'PY'
from pathlib import Path
import os
from urllib.request import Request, urlopen

state_dir = Path(os.environ.get("TENNIS_DISPLAY_STATE_DIR") or Path.home() / ".local/state/tennis-direct")
token = (state_dir / "device.token").read_text().strip()
request = Request(
    "http://127.0.0.1:8766/v1/snapshot",
    data=bytes(32_000),
    headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "application/octet-stream",
        "X-Tennis-Display": "1",
        "X-Tennis-Voice": "1",
    },
)
with urlopen(request, timeout=12) as response:
    wire = response.read(128)
assert wire == b"TENNIS_VOICE1\nERROR,NO_SPEECH\n", "语音接口静音检查未通过"
print(wire.decode("ascii"), end="")
PY
```

最后用开发板通过公开 HTTPS 入口录一句话，按 [语音原型实机验收](../examples/arduino/Tennis_RLCD_Voice/README.md#2026-12-06-实机验收) 的顺序检查条件预览、长按确认及日历回读。部署凭据、模型文件、Python 环境和所有录音均留在运行设备的私有目录。

回归「明天」和「周六」时，用 VPS 的北京时间核对具体日期，并分别检查早晚场。未能明确日期或早晚的请求应返回 `ERROR,DATE` 或 `ERROR,TIME`，板端显示 `SAY AGAIN`。只有长按确认才按预览的日期和时段查询。 [相对日期和早晚时段复测](../examples/arduino/Tennis_RLCD_Voice/README.md#2026-12-06-相对日期和早晚时段复测)

支持语音附近查询的固件可以识别「查附近，明天晚上六点到八点」。部署新版 `voice_query.py` 后，语音 POST 返回 `TENNIS_VOICE1` 和 `NEAR,YYYY-MM-DD,HH,HH`。板端先显示黑白计分牌预览，长按 `KEY` 确认后再发送同条件的三场馆 GET 请求。 [语音附近查询操作与实机结果](../examples/arduino/Tennis_RLCD_Voice/README.md#2026-12-06-附近语音实机验证)

### 语音 504 与分段计时

实测发现线上 Nginx 的附近语音路由原本只等待上游 5 秒。用同一 Nginx 程序在回环地址复现时，上游先收齐 136704 字节，再等 6.2 秒写响应。5 秒配置返回 HTTP `504`，Nginx 报告等待上游响应头超时。改用 15 秒后返回 HTTP `200`。

线上该路由的 Nginx 上游读取超时已更新为 15 秒，固件将语音 POST 的 HTTP 读超时设为 18 秒。后端读取 PCM 的预算为 3 秒，识别预算为 7 秒。Wi-Fi 连接、TLS 握手、余场 GET 和二维码轮询沿用原计时。

板端 `TENNIS_VOICE TIMING` 记录 HTTP 状态、PCM 字节数、请求总耗时和读到的响应字节数。VPS 日志中的 `TENNIS_VOICE_TIMING` 分别记录 `upload_ms`（从代理读取 PCM）、`asr_ms`（识别和解析）与 `response_ms`（向代理写响应）。板端的总耗时另含 TLS、设备到代理的传输和等待时间。日志只记录数值与固定结果标签。

排查期间还观测到一次主机内存与 I/O 压力同时升高，SSH 和普通日历也超时。服务恢复初期采样时，可用内存约 56 MiB。当 Linux 报告的可用内存低于 256 MiB，语音接口返回 `ERROR,BUSY`，该次请求不启动识别进程。客户端可在内存恢复后重新录音。

```sh
journalctl --user -u tennis-display-direct.service --since "5 minutes ago" | grep TENNIS_VOICE_TIMING
```

如需停用语音，从当前启动配置移除两项语音环境变量或对应的命令行参数，重启显示服务并用开发板验证日历回读。

## 9. 金桥站附近场馆

附近页以浦东新区 9 号线金桥站的高德位置 `31.260850, 121.611336` 为中心，使用与场馆目录同坐标系的直线距离筛选 10 公里范围。三场馆版显示绿茵、禹洲和碧云。碧云网球中心位于川桥路 180 号，距金桥站约 2.18 公里。 [金桥站](https://www.amap.com/place/BV10960993) · [碧云网球中心](https://tennismap.cn/courts/858)

### 板端使用

1. 在日历短按 `KEY` 选日期，并确认顶部的查询时段。
2. 长按 `KEY` 进入场地详情，短按到 `NEAR`，再长按打开。
3. 同一屏对照三家场馆的距离、可订结果、已核实的合计起价和采集时间。三家使用页头所示的同一日期和时段，`CAP` 分别对应各家的观察。短按刷新这一页，长按回到日历。

已确认同一片场覆盖整个时段时显示可订片数。只确认至少一小时时显示 `1H OPEN`。只有完整核实无可订时才显示 `NO OPEN`。所选时段的证据不足时显示 `UNKNOWN` 和 `CAP --`。`FROM` 表示已核实的最低合计价，按同一片场在该时段的逐小时价格求和。

### VPS 采集配置

三场馆固件通过认证 HTTPS 请求 `X-Tennis-Calendar: 6,YYYY-MM-DD,HH,HH`，响应为 `TENNIS_NEAR2`。现有双场馆固件继续使用 `5` 和 `TENNIS_NEAR1`。先在 VPS 一起更新 `serve_snapshot.py`、`nearby_snapshot.py` 和同目录的 `nearby_jinqiao.json`，再烧录三场馆固件。绿茵继续写入日历网格缓存，禹洲和碧云分别写入私有运行目录的 `nearby-second-grids.json` 和 `nearby-third-grids.json`。板端串口命令 `TENNIS_NEAR_STATUS` 可核对全部字段。

先确认 `tennis-monitor.service`、绿茵采集和认证 HTTPS 接口在同一 VPS 运行。禹洲采集入口 `diagnose_scroll_morning.py` 与时段缓存模块 `collect.py` 位于 [本仓库的禹洲采集目录](../deploy/tennis-display/yuzhou/)。两者依赖 VPS 上的私有 `~/tennis` 源码和虚拟环境，复用 `~/.config/tennis/green-session.json`、其 `screen_config` 指向的窗口配置、现有微信窗口和中英文 OCR 环境。`probe-window.json` 每次运行时生成。

在 `~/.config/tennis-display/display.env` 更新第二家脚本的绝对路径。下例使用 `ubuntu` 账号。

```sh
TENNIS_DISPLAY_NEARBY_CAPTURE=/home/ubuntu/.config/tennis/nearby-second/diagnose_scroll_morning.py
```

新版显示侧源码部署到 VPS 后，从源码根目录安装采集脚本和用户单元。绿茵采集成功退出后，才串行启动第二家。

```sh
capture="$HOME/.config/tennis/nearby-second"
units="$HOME/.config/systemd/user"
trigger="$units/tennis-display-green-collect.service.d"
install -d -m 0700 "$capture"
install -m 0600 deploy/tennis-display/yuzhou/diagnose_scroll_morning.py \
  deploy/tennis-display/yuzhou/collect.py "$capture/"
mkdir -p "$trigger"
install -m 0644 deploy/tennis-display/tennis-display-nearby-collect.service "$units/"
install -m 0644 deploy/tennis-display/tennis-display-green-collect.service.d/nearby-after-green.conf "$trigger/"
```

重新加载单元并检查依赖。手动验收前先确认绿茵采集处于空闲状态，两家复用同一个受控微信窗口的会话锁。

```sh
systemctl --user daemon-reload
systemctl --user restart tennis-display-direct.service
systemctl --user show tennis-display-green-collect.service -p OnSuccess -p ActiveState
systemctl --user show tennis-display-nearby-collect.service -p LoadState
```

绿茵空闲时，可用 `systemctl --user start tennis-display-nearby-collect.service` 单独验证第二家。该单元使用现有 Tennis 虚拟环境，把北京时间当天至第二个周日的日期通过重复的 `--date` 参数交给私有脚本。采集器在同一个受控微信会话下逐日期核对预约网格，每核实一天便单独更新当天的缓存及采集时间。场馆尚未开放的日期、无法核对的小时及超过 35 分钟的缓存显示未知。用开发板打开同日期、同时段的 `NEAR`，核对 `TENNIS_NEAR_STATUS` 和当前 VPS 响应。部署凭据及采集私有配置都在 Git 忽略的本地或 VPS 目录保管。

### 碧云采集调度

碧云采集入口和缓存模块复用现有 Tennis 虚拟环境及运行配置。安装后，在 `display.env` 中把 `TENNIS_DISPLAY_NEARBY_THIRD_CAPTURE` 设为入口 `capture_biyun.py` 的绝对路径。 [碧云适配器](../deploy/tennis-display/biyun/)

```sh
units="$HOME/.config/systemd/user"
trigger="$units/tennis-display-nearby-collect.service.d"
capture="$HOME/.config/tennis/nearby-third"
install -d -m 0700 "$capture"
install -m 0600 deploy/tennis-display/biyun/capture_biyun.py deploy/tennis-display/biyun/collect.py "$capture/"
mkdir -p "$trigger"
install -m 0644 deploy/tennis-display/tennis-display-nearby-third-collect.service "$units/"
install -m 0644 deploy/tennis-display/tennis-display-nearby-collect.service.d/third-after-nearby.conf "$trigger/"
systemctl --user daemon-reload
systemctl --user show tennis-display-nearby-collect.service -p OnSuccess -p OnFailure
systemctl --user show tennis-display-nearby-third-collect.service -p LoadState -p Result
```

碧云跟在禹洲批次结束后运行，禹洲成功或失败退出都会触发碧云单元。三家使用同一把微信窗口会话锁。手动验收前确认绿茵和禹洲都空闲，再启动 `tennis-display-nearby-third-collect.service`。碧云仅发布已经核对到日期、场号和小时边界的记录。

### 2026-12-06 附近页实机对照

开发板从日历选中 `12/07 07:00–08:00`，进入详情后切到 `NEAR`，两家结果同屏显示。串口与认证 HTTPS 响应逐项一致。

| 场馆 | 距金桥站（直线） | 同一小时可订 | 已核实合计起价 | `CAP`（北京时间） |
| --- | ---: | ---: | ---: | --- |
| 绿茵网球中心 | 0.485 km | 3 片 | 80 元 | 12/06 19:59:58 |
| 禹洲国际网球场 | 0.650 km | 1 片 | 100 元 | 12/06 20:24:19 |

禹洲的现行采集配置核对金港路 333 号、网格日期及室外 1 号场的小时边界。该轮核实的禹洲网格只覆盖 `03:00–08:00`，其他日期和时段以各轮实际读取结果为准。

### 逐日采集实机复验

本轮 VPS 的调度范围为北京时间 `2026-12-06` 至 `2026-12-13`。开发板通过 Wi-Fi 直连认证 HTTPS。逐次核对了屏幕页头和余场、板端串口结果以及 VPS 响应。

| 查询日期与时段 | 绿茵 | 禹洲 |
| --- | --- | --- |
| `12/08 07:00–08:00` | `3 OPEN`，`CAP 12/06 20:39:54` | `UNKNOWN`，`CAP --` |
| `12/07 08:00–09:00` | `3 OPEN`，`CAP 12/06 20:39:09` | `1 OPEN`，`CAP 12/06 20:55:38` |
| `12/08 08:00–09:00` | `UNKNOWN`，`CAP --` | `1 OPEN`，`CAP 12/06 20:59:58` |

第一组从日历短按选日期后进入 `NEAR`。第二组用 BOOT 语音临时切换日期和时段，确认后再进入 `NEAR`。第三组维持第二组的时段，用 KEY 改到下一日，验证两家的可订数和 `CAP` 都按新日期读取。

同轮 VPS 批次实际写入禹洲 `12/07–12/12` 的独立记录。`12/06` 的场号未通过核验，`12/13` 的日期卡在有限次横向滚动后仍未能核验，这两天的禹洲结果为 `UNKNOWN / CAP --`。

### 三场馆实机对照

2026-12-06 烧录三场馆固件并校验。开发板通过 Wi-Fi 直接访问 VPS。`12/07 07:00–08:00` 时，碧云缺少该小时的证据，显示 `UNKNOWN / CAP --`。临时切到 `12/07 18:00–19:00` 后，用户确认三家同屏。以下结果与认证 HTTPS 和板端串口的三条状态逐项一致。

| 场馆 | 可订片数 | 已核实起价 | `CAP`（北京时间） |
| --- | ---: | ---: | --- |
| 绿茵网球中心 | 3 | 120 元 | 12/06 21:15:18 |
| 禹洲国际网球场 | 1 | 150 元 | 12/06 21:19:53 |
| 碧云网球中心 | 3 | 150 元 | 12/06 21:31:06 |

碧云的三片场地为室外 01、02、03，来自已核对川桥路 180 号、预约日期和该小时边界的韵动吧网格。

北京时间 `12/06 21:34:10` 手动启动正式单元 `tennis-display-nearby-third-collect.service`。该批次写入了新快照，碧云在同一时段仍为 `3 OPEN`，`CAP` 更新为 `12/06 21:36:04`。开发板停在附近页时自动读到新时间，三条串口状态再次与 VPS 响应一致。
