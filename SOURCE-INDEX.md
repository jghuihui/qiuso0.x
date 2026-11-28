# QIUOS 源码总览（v0.2.0）

本目录是 QIUOS 全部**自研源码**的整理版，可直接阅读、修改、重建 ISO。
版本：`0.2.0`（内核 6.12.119，原生 GTK3 桌面，内置 QIU++ 语言）

| 项目 | 数值 |
|---|---|
| 自研源码总量 | 约 8,100 行 Python / Shell / JS + 2,500 行 HTML / CSS |
| 文件数 | 183 |
| 对应镜像 | `QIUOS-0.2.0.iso`（构建后生成；重建需原始内核/rootfs 工程树） |
| SHA-256 | 见 `ISO-SHA256.txt`（构建后生成） |

---

## 目录结构

```
QIUOS-src-0.1.7/
├── SOURCE-INDEX.md                  ← 本文件
├── ISO-SHA256.txt                   ← 镜像校验和
├── 1.0/ ← QIU++ 编程语言（C 编译器，Linux C 后端，示例）
├── 01-backend/                      ← qiuosd 真实后端（Python / FastAPI）
├── 02-native-desktop/               ← 原生 GTK3 桌面、OOBE 与 13 个应用
├── 03-rootfs-overlay/               ← 打进镜像的自研配置/命令（按镜像内真实路径）
├── 04-scripts/                      ← ISO 构建、会话启动、验证脚本
├── 05-kernel-config/                ← 内核 6.12.119 完整 .config
├── 06-qiu-cloud/                    ← 官网 / 下载站 / 在线更新服务 + QEMU 云实例
├── 07-legacy-web/                   ← 早期 Web 版组件（安装器 / 输入法 / 旧下载站）
└── 08-docs/                         ← 技术文档与实机验证截图
```

---

## 1.0 —— QIU++ 编程语言（v0.2.0 新增）

自研静态类型语言，编译器为 C 编写。Windows 版保留 PE 原生后端；Linux 版（bash build.sh linux）仅用 C 后端调用 gcc 生成 ELF，禁用 Windows PE 后端。ISO 中安装到 `/opt/qiuos/qiu/bin/qiuc`，桌面提供 QIU++ IDE（`apps/qiuide.py`）。

| 文件 | 职责 |

|---|---|
| `src/main.c` | 编译器驱动：`build/run/check/c` 子命令，QIU_LINUX_BUILD 宏控制平台分支 |
| `src/lexer.c` / `parser.c` / `codegen.c` / `opt.c` | 词法 / 语法 / C 代码生成 / 优化 |
| `runtime/qiu_runtime.h` | 运行时库（Linux 下 GUI API 为 stub） |
| `examples/*.qiu` | 示例程序 |
| `build.sh` | Windows / Linux 构建 |

---

## 01-backend —— QIUOS 真实后端（1,385 行）

所有桌面应用、终端、文件管理器、QIU Safe、驱动中心都通过 HTTP 调用这一层，**不是前端模拟**。

| 文件 | 行数 | 职责 |
|---|---|---|
| `server.py` | 547 | FastAPI 主服务（`127.0.0.1:8890`），33 个 REST 接口、会话校验、命令执行与确认机制 |
| `drivers.py` | 332 | 枚举 `/sys` 下 PCI / USB 设备，用 `modules.alias` 反查候选驱动，解析 `dmesg` 判定固件缺失，提供加载 / 重载 / 一键安装 |
| `wifi.py` | 259 | 无线：`iw` 扫描 + `wpa_supplicant` 连接 + `udhcpc` 取址；有线：载波探测 + DHCP 重试；完全不依赖 NetworkManager |
| `qiu_safe.py` | 247 | QIU Safe For Linux 的安全规则引擎（命令拦截、路径保护、审计日志、威胁分级） |

**主要接口**

```
GET  /api/config  /api/session  /api/system/info  /api/system/processes
POST /api/exec    /api/exec/confirm  /api/system/kill
GET  /api/fs/list /api/fs/read     POST /api/fs/mkdir /write /delete /rename
GET  /api/safe/stats /audit /rules POST /api/safe/toggle /inspect
GET  /api/drivers /api/drivers/summary /api/drivers/firmware
POST /api/drivers/load /reload /apply-all /bt-power
GET  /api/net/wifi/interfaces /scan /status
POST /api/net/wifi/connect /disconnect
GET  /api/net/eth/status           POST /api/net/eth/connect
```

---

## 02-native-desktop —— 原生 GTK3 桌面（2,776 行）

0.1.6 起彻底删除 Chromium 套壳，全部改为 GTK3 原生窗口（Xorg + Openbox + xcompmgr）。

| 文件 | 行数 | 职责 |
|---|---|---|
| `qiuos-shell/shell.py` | 476 | 桌面主程序：壁纸、顶栏（时间/网络/电量）、Dock、开始菜单、窗口调度 |
| `qiuos-shell/theme.py` | 134 | 设计系统：配色、字号、圆角；SVG 图标以 Cairo 现场渲染成位图；`GLOBAL_CSS` 全局暗色化 |
| `qiuos-shell/oobe.py` | 678 | 首次启动向导 7 步：语言 → 时区 → 账户 → 网络 → 驱动 → 摘要 → 完成；写 locale / 时区 / 用户 / `desktop.json` / `oobe-done` |
| `apps/drivers.py` | 319 | 驱动与硬件：设备表格、状态徽章、一键安装、固件缺失清单、模块重载 |
| `apps/update.py` | 236 | 系统更新：查询 → 下载（进度）→ 校验 → 备份 `/home` → 挂载新镜像 → 重装 |
| `apps/safe.py` | 184 | QIU Safe 控制台：拦截统计、规则开关、审计流水 |
| `apps/terminal.py` | 173 | 终端：真实 PTY 接后端 `/api/exec`，支持确认式危险命令 |
| `apps/file_manager.py` | 143 | 文件管理器：真实文件系统浏览、新建 / 重命名 / 删除 |
| `apps/settings.py` | 129 | 设置：显示、网络、账户、关于（写 `desktop.json` 驱动 Dock 固定项） |
| `apps/notes.py` | 46 | 便签（持久化到 `~/.local/share/qiuos/notes`） |
| `apps/calculator.py` | 50 | 计算器 |
| `apps/about.py` | 37 | 关于本机：版本、内核、构建时间 |

> CSS 约定：控件用 `widget.set_name("qiu-xxx")`，样式表必须写 `#qiu-xxx`（不是 `.qiu-xxx`）。0.1.6 之前的样式失效就是这个原因。

---

## 03-rootfs-overlay —— 镜像内自研文件（891 行）

按镜像内绝对路径组织，可直接 `rsync -a 03-rootfs-overlay/ <rootfs>/` 覆盖。

| 路径 | 行数 | 职责 |
|---|---|---|
| `usr/local/bin/qiu-install` | 301 | 系统安装器：GPT 分区（EFI 512MiB + ext4）→ 格式化 → `unsquashfs` 解包 → 生成 fstab → `grub-install`（UEFI + BIOS 双支持）。默认只打印计划，`--yes` 才落盘 |
| `usr/local/bin/qiu-update` | 295 | 在线更新：`check` 查 API 比对版本 → `download`（Range 续传 + SHA-256 校验）→ `apply`（备份 `/home` → 挂载新 ISO → 重装 → 重启）→ `status` / `auto` |
| `usr/local/bin/qiuos-session.sh` | 131 | 图形会话启动链：Xorg vt7 → `chvt 7` → Openbox → `xcompmgr -f` → qiuosd → bluetoothd/dbus → 有线 DHCP → 首启拉起 OOBE |
| `usr/local/bin/qiu-rfkill` | 112 | 射频开关，直接读写 `/sys/class/rfkill`，替代 rfkill 包 |
| `usr/share/udhcpc/default.script` | 52 | busybox udhcpc 的租约脚本（设 IP / 路由 / DNS） |
| `usr/share/themes/QIUOS-Dark/openbox-3/themerc` | — | Openbox 暗色标题栏主题（去掉默认浅蓝灰边框） |
| `etc/xdg/openbox/rc.xml` | — | 窗口管理器配置，主题指向 `QIUOS-Dark` |
| `etc/systemd/system/qiuos-desktop.service` | — | 开机自启图形会话的 unit |
| `etc/qiuos-release` / `etc/issue` | — | 版本标识（`PRETTY_NAME="QIUOS 0.2.0"`） |

---

## 04-scripts —— 构建与验证（1,032 行）

| 文件 | 职责 |
|---|---|
| `build_iso.sh` | 341 行，**主构建脚本**：同步 shell/backend 到 rootfs → `modules_install` → 生成双启动 initramfs（Live squashfs + 磁盘 root=UUID）→ `mksquashfs` → `grub-mkrescue` 混合 ISO → 自动写 `update.json`、下载页哈希/大小 |
| `qiuos-session.sh` | 会话脚本的工作副本（产出时安装到 `/usr/local/bin`） |
| `start_services.sh` | 单独拉起 qiuosd 等后台服务，便于调试 |
| `gen_svg_icons.py` | 生成全套 SVG 图标集（强制 SVG，不用 emoji / 位图） |
| `gen_wallpaper.py` | 生成默认壁纸 |
| `migrate_icons_to_svg.py` | 把旧位图图标迁移为 SVG 并改写引用 |
| `remove-third-party-apps.py` | 清理 rootfs 中不需要的第三方桌面应用 |
| `sync_site_version.py` | 把版本号 / 哈希 / 体积同步进官网三个页面与 `update.json` |
| `run-qemu.sh` | 本地启动 ISO：带 `usb-tablet`（鼠标精准）+ `usb-kbd`（键盘兼容）+ `-k` 布局映射 |
| `verify_backend.py` | 后端接口连通性验证 |
| `verify_desktop.py` | 桌面组件自检 |
| `verify_multiusers.py` | 多用户隔离验证 |

---

## 05-kernel-config —— 内核配置

`qiuos-kernel-6.12.119.config` 是实际编译用的完整配置（149KB）。关键项：

| 类别 | 已启用 |
|---|---|
| 显卡 | `DRM_I915`、`DRM_AMDGPU`、`DRM_NOUVEAU`、`DRM_BOCHS`、`DRM_QXL`、`DRM_CIRRUS_QEMU`、`DRM_VIRTIO_GPU`、`FB_EFI`/`FB_VESA` |
| 无线 | `IWLWIFI` + `IWLMWM`、`RTW88`、`RTW89`、`ATH10K`、`ATH11K`、`MT76`、`BRCMFMAC` |
| 蓝牙 | `BT`、`BTUSB`、`BT_HCIUART` |
| 存储 | `NVME_CORE`、`BLK_DEV_NVME`（=y）、`ATA`/`AHCI`、`USB_STORAGE`、`MMC`、`VIRTIO_BLK` |
| 文件系统 | `SQUASHFS`、`OVERLAY_FS`、`EXT4`、`BTRFS`、`XFS`、`VFAT` |
| 固件解压 | `FW_LOADER_COMPRESS_ZSTD` / `XZ` / `LZ4` / `LZO`（5422 个 `.zst` 固件依赖它） |

重建：`cd kernel/linux-6.12.119 && cp <本文件> .config && make olddefconfig && make -j$(nproc) bzImage modules`

---

## 06-qiu-cloud —— 官网 / 下载站 / 在线更新服务（1,018 行）

| 文件 | 行数 | 职责 |
|---|---|---|
| `server.js` | 606 | Node 服务：注册登录（bcrypt + session）、`/api/update/latest` 更新接口、ISO 直链（Range 206 / HEAD / 防目录穿越）、分享码校验 |
| `vm-manager.js` | 237 | 在服务器上真起 QEMU 实例（创建/启动/停止/串口日志），每实例分配 VNC 端口 |
| `ws-bridge.js` | 175 | WebSocket ↔ VNC 的 TCP 桥，把浏览器 noVNC 接到 QEMU 的 `-vnc` |
| `public/index.html` | — | 首页 |
| `public/download.html` | — | 下载页：版本、特性、大小、SHA-256、直链与「复制直链」 |
| `public/console.html` | — | 登录后的云实例控制台（启动/停止/连接 VNC） |
| `public/vm.html` | — | noVNC 页面容器 |
| `public/update.json` | — | 更新清单：`version` / `isoUrl` / `sha256` / `size` / `notes` / `minVersion`，`qiu-update check` 读的就是它 |
| `public/noVNC/` | — | noVNC 前端（第三方，未打包 vendor 体积） |
| `db.example.json` | — | 用户库结构样例 |

启动：`cd 06-qiu-cloud && PORT=3000 node server.js`
**在线更新链路**：`qiu-update check` → `GET /api/update/latest` 比对版本 → `download` 拉 ISO 并校验 → `apply` 备份 `/home`、挂载、重装、重启。

---

## 07-legacy-web —— 早期 Web 版组件（保留存档）

`installer/`（Web 安装器，Python + 前端）、`ime/`（QIU 输入法，词库 + 引擎）、`download-site/`（第一版下载站）。
这些是 0.1.6 之前的实现，桌面已改原生，仅作历史参考。

---

## 08-docs —— 文档与实机截图

`README.md` 是完整技术文档（架构、启动链、驱动/OOBE/在线更新章节、验证记录）。
`screenshots/` 按版本归档 QEMU 实机截图：v0.1.4（Web 桌面）、v0.1.5、v0.1.7（OOBE 六步 + 桌面 Dock）。

---

## 如何重建 ISO

```bash
# 需要 Linux 宿主：squashfs-tools xorriso grub-pc-bin grub-efi-amd64-bin mtools rsync
# 目录须保持原项目布局（本包为整理版，重建请用原 QIUOS/ 工程树）：
#   QIUOS/{kernel/linux-6.12.119, rootfs/noble, native-desktop, backend, scripts}
cd QIUOS && bash scripts/build_iso.sh
```

未包含在本包中的大体积内容（按需另行取得）：

| 内容 | 体积 | 说明 |
|---|---|---|
| 内核源码树 `kernel/linux-6.12.119/` | 2.9 GB | Linux 6.12.119 官方源码 + 本包内 `.config` |
| `rootfs/noble/` 完整根文件系统 | 2.4 GB | debootstrap Ubuntu noble + 本包 `03-rootfs-overlay` |
| 固件 `/lib/firmware` | 389 MB | linux-firmware 子包，5422 个 `.zst` |
| 编译产物 `.ko` | 88 个模块 | 由 `.config` 编译得到 |
| 各版本 ISO | 0.6–1.1 GB | 构建产物 |
