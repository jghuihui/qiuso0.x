# QIUOS 项目

> 基于 Linux 内核 + 原生 GTK3 桌面的自制操作系统。
> 内核用 Linux，桌面/输入法/安装程序全部自研或深度定制。
>
> **v0.2.0 变更：QIU++ 编程语言 + 原生 IDE + 系统监视器/图片查看器/星火商店 + 全面驱动增强**
> **v0.1.7 变更：驱动/固件齐备 + 首次启动向导 + 在线更新与重装**
> **v0.1.6 重大变更：彻底移除 Chrome 套壳桌面，改为真正的原生 GTK3 桌面**

## 进度总览

| 模块 | 状态 | 说明 |
|------|------|------|
| 开发环境 | ✅ | 内核编译 + ISO 构建 + 分区工具链 |
| Linux 内核 | ✅ | 6.12.119 LTS 自编译，bzImage 14MB |
| 桌面底座 | ✅ | **原生 GTK3 Shell**（暗夜极简 / SVG 图标 / 无浏览器套壳） |
| 第三方应用清除 | ✅ | 移除 54 个应用 + 53 个图标 |
| 多用户隔离 | ✅ | Web 桌面层账户快照隔离（独立设置/文件/桌面/PIN） |
| OOBE 软件预装 | ✅ | 勾选 Python/Java/Go/Node.js 等，真实 apt 安装 |
| QIU++ 编程语言 | ✅ | Linux C 后端编译器 qiuc（gcc → ELF）+ 原生 GTK3 IDE |
| 新桌面应用 | ✅ | 系统监视器、图片查看器、星火应用商店（OOBE 可选） |
| QIU IME 输入法 | ✅ | 自研 Web 拼音输入法，实测可用 |
| 图形安装程序 | ✅ | 真实磁盘扫描/分区/格式化/安装逻辑 |
| rootfs | ✅ | Ubuntu noble + Xorg + Openbox + GTK3 + qiuosd（1.9G，overlay 可写） |
| 统一真实后端 | ✅ | qiuosd：真实命令执行 / 文件 CRUD / 系统信息 |
| QIU Safe For Linux | ✅ | 防格机 / 防恶意脚本 / 防危险删除，21 条规则 |
| QIU 文件（真实磁盘）| ✅ | 文件管理器直连后端，真实读写 /home |
| 终端真实连接 | ✅ | 命令经后端真实 shell 执行 + QIU Safe 审计 |
| 全 SVG 图标体系 | ✅ | 23 个应用/品牌图标 + 3 张 OOBE 插图自绘 SVG，PNG 图标零残留 |
| 开机界面 v2 | ✅ | 量子轨道标志 + 进度条 + 阶段状态文字（暗夜极简配色） |
| 在线下载站 | ✅ | 直链下载页 + 注册登录 + 更新 API（Node 单进程，Range 断点续传） |
| 驱动与固件 | ✅ | 显卡/无线/蓝牙驱动 88+ 模块 + 5422 个固件，驱动中心可加载/重载 |
| 首次启动向导 | ✅ | 原生 GTK3 七步 OOBE，真实写 locale/时区/账户/网络 |
| 在线更新 | ✅ | 查版本 API → 断点下载 → SHA-256 → 备份 /home → 自动重装 |
| 启动链路 | ✅ | 已用 QEMU(BIOS/UEFI) 实测启动到桌面 |
| 可启动 ISO | ✅ | **QIUOS-0.2.0.iso（原生桌面 + QIU++ IDE + 新应用 + 全面驱动，BIOS+UEFI）** |

## 在线下载

**分享链接**：https://abdce0b5daee9896f.app.workbuddy.host/?sharecode=EGOETDMGIG

**ISO 直链**（可交给下载工具，支持 Range 续传）：
`https://abdce0b5daee9896f.app.workbuddy.host/QIUOS-0.2.0.iso?sharecode=EGOETDMGIG`

**更新 API**：`GET /api/update/latest?sharecode=EGOETDMGIG` → `{version, isoUrl, sha256, size, notes}`

- 站点源码：`qiu-cloud/`（`server.js` 单进程：账号 + 实例配置 + Web 桌面 + ISO 分发 + /api/update/latest）
- 服务特性：Range 206 / HEAD / Content-Disposition attachment / 目录穿越防护
- 发布方式：`.cloudstudio` 中 `PORT=3000 node server.js`
- 凭据说明：`?sharecode=` 是访问凭据，直链缺少它会返回 403；`qiu-update` 已在查询与下载时自动追加
- 校验和：`a9f0d3f61d89583c04efb3f9748eb2d78d6864c41dffa41b5225e955fcea45bc`（1,158,871,040 字节）

## 🎉 交付成果

**`/workspace/QIUOS/QIUOS-0.2.0.iso`** — 可启动 Live ISO

- 内核：Linux 6.12.119（自编译，squashfs/overlay/virtio/nvme 全部内置，bochs-drm 内置、qxl/cirrus 模块）
- 引导：GRUB 双模式（BIOS El-Torito + UEFI BOOTX64.EFI）
- 根文件系统：squashfs（Ubuntu noble 基础 + 驱动 + 固件）+ overlayfs 可写层
- 开机自启：Xorg + Openbox + xcompmgr + 原生 GTK3 Shell；首次启动进 OOBE
- 账户：OOBE 现场创建（useradd + chpasswd + sudo 组），密码经 shadow 校验
- 自研组件：桌面 Shell、OOBE、驱动中心、系统更新、QIU Safe、安装器、qiuosd 全部内置于 `/opt/qiuos/`

> 已在 QEMU 实测：BIOS 引导 → OOBE 七步（语言/时区/账户/网络/驱动/完成）→ 进入原生桌面（见 `docs/screenshots/v017/`）。

## 核心特性

### 0a. 驱动 / OOBE / 在线更新（v0.1.7）

**SHA-256**：`a9f0d3f61d89583c04efb3f9748eb2d78d6864c41dffa41b5225e955fcea45bc`
**大小**：1,158,871,040 字节（约 1.1 GiB）

v0.1.7 补齐真机可用性的最后一块：**驱动与固件、首次启动向导、在线更新与重装**。

#### 驱动与固件

| 类别 | 驱动 | 状态 |
|---|---|---|
| Intel 核显 | `i915` | 内核内置 |
| AMD 显卡 | `amdgpu`（含 SI/CIK） | 模块 |
| NVIDIA 显卡 | `nouveau` | 模块 |
| Intel 无线 | `iwlwifi` + `iwlmvm` + `iwlwifi-mld` | 模块 |
| Realtek 无线 | `rtw88` / `rtw89` 全系列 | 模块 |
| Qualcomm 无线 | `ath10k` / `ath11k` | 模块 |
| MediaTek 无线 | `mt76` 全家桶（7921/7922/7925/7996） | 模块 |
| Broadcom 无线 | `brcmfmac` | 模块 |
| 蓝牙 | `bluetooth` + `btusb` + `hci_uart`(BCM/QCA/Intel) | 模块 |
| 有线 | `r8169` / `e1000e` / `igb` | 内置/模块 |
| 虚拟显卡 | `bochs-drm`（QEMU std VGA）/ `qxl` / `cirrus` | 内置/模块 |
| 存储 | `nvme` / `ahci` / `usb-storage` / `mmc` | 内置 |

固件：`linux-firmware` 子包（intel/realtek/amd/nvidia/mediatek/broadcom/qualcomm/marvell/misc）
共 **3125 个文件 / 389 MB**，随 ISO 打包，zstd 压缩，内核开启 `FW_LOADER_COMPRESS_ZSTD`。

工具链：`kmod`(modprobe/depmod)、`iw`、`wpa_supplicant`、`bluez`(bluetoothd/bluetoothctl)、
`lspci`、`lsusb`、`qiu-rfkill`（自研射频开关）。

驱动管理界面：`驱动与硬件`（Dock 与应用菜单）——枚举 PCI/USB、状态徽章、
一键安装可用驱动、固件缺失清单、模块重载。
后端接口：`GET /api/drivers`、`POST /api/drivers/load|reload|apply-all`、`GET /api/drivers/firmware`。

桌面 Dock 固定 8 项（均指向真实可运行的原生应用，无占位入口）：
开始菜单 · 文件管理器 · 终端 · 驱动与硬件 · 系统更新 · QIU Safe · 便签 · 设置。
其余应用（计算器 / 关于）在开始菜单内。

#### 首次启动向导（OOBE）

原生 GTK3 全屏向导：欢迎 → 语言 → 时区 → 账户 → 网络 → 驱动 → 完成。
真实写入 `/etc/default/locale`、`/etc/localtime`、`useradd`+`chpasswd`、
`wpa_supplicant` 联网、桌面配置 `/var/lib/qiuos/desktop.json`。
完成后写 `/var/lib/qiuos/oobe-done`，之后启动直接进桌面。

#### 无线网络

不依赖 NetworkManager：`iw` 扫描 → `wpa_supplicant` 关联 → `udhcpc` 取地址。
接口：`GET /api/net/wifi/scan|status`、`POST /api/net/wifi/connect|disconnect`。

#### 在线更新与重装

```
qiu-update check     # 查 /api/update/latest 与本地 /etc/qiuos-release 比对
qiu-update download  # Range 断点续传 + SHA-256 校验
qiu-update apply     # 备份 /home → qiu-install --mode upgrade → 重装 → 重启
```

实测记录（本地站点 + QEMU）：查询返回 correct 版本/哈希/大小；下载链路对正确 SHA-256 放行、
错误哈希拦截；本地已有完整文件时服务器返回 416 会自动改为完整重下；`apply` 在 Live 环境
给出「请先用 qiu-install 安装到磁盘」的友好提示；`backup_home()` 用 tar 打包 `/home` 到
`/var/lib/qiuos/backup`。公网站点需 `?sharecode=`，客户端已自动为查询与相对 isoUrl 追加。

重装执行器 `qiu-install`：GPT 分区（EFI 512MiB + root ext4）→ 格式化 →
从新 ISO 的 squashfs 解包 → 恢复/保留用户文件 → 写 fstab → grub-install（BIOS+UEFI）→ grub.cfg。
initramfs 同时支持 **Live(squashfs+overlay)** 与 **磁盘安装(root=UUID)** 两种启动。

图形入口：`系统更新`（Dock 应用菜单）。服务端接口：`GET /api/update/latest`（读 `public/update.json`）。

#### QIU Safe For Linux 增强

新增规则类别：`driver`（卸载关键驱动）、`system-install`（写盘/重装）、`privacy`（读 shadow/私钥）。
安全中心界面：`QIU Safe`（统计 / 规则目录 / 审计日志 / 总开关）。

### 0b. 原生桌面改造（v0.1.6）

**SHA-256**：`a9f0d3f61d89583c04efb3f9748eb2d78d6864c41dffa41b5225e955fcea45bc`
**大小**：734,681,088 字节（约 700 MiB）


v0.1.6 把 ISO 内的 **Chrome kiosk 套壳桌面彻底删除**，改为真正的原生桌面：

| 项目 | v0.1.5（旧） | v0.1.6（原生） |
|---|---|---|
| 桌面渲染 | Chrome 加载 HTML/CSS | Python GTK3 原生控件 |
| 图标 | Web SVG/CSS | GTK Pixbuf 渲染 SVG |
| 壁纸 | HTML background | GdkPixbuf 铺满 |
| 终端 | Web 前端 | 原生 GTK 终端 → qiuosd `/api/exec` 真实执行 |
| 文件管理器 | Web 前端 | 原生 GTK → qiuosd `/api/fs/*` 真实读写 |
| 设置/便签/计算器 | Web 应用 | 原生 GTK 窗口 |
| 浏览器依赖 | 必需 | **完全移除** |

源码：`native-desktop/qiuos-shell/`（shell.py 桌面 shell + apps/ 原生应用 + theme.py 主题）
安装位置：ISO 内 `/opt/qiuos/shell/`，启动脚本 `/usr/local/bin/qiuos-session.sh`
图形依赖：GTK3 typelib（Gtk/Gdk/GdkPixbuf/Pango/cairo/Atk/xlib/GdkX11）随 ISO 打包
窗口管理器：Openbox（原生 X11 WM）

### 0. 启动链路修复（v0.1.5，实机可用）

v0.1.4 及以前在真机上「开机黑屏、只剩一个光标」。用 QEMU + 串口日志逐层定位，修掉四个独立缺陷：

| # | 缺陷 | 现象 | 修复 |
|---|------|------|------|
| 1 | BIOS 引导镜像直接用了 `grub-mkimage` 生成的 `core.img` | El Torito(no-emul) 首扇区必须是 `cdboot.img`，否则 BIOS 只加载 2KB 垃圾，GRUB 菜单乱码并卡死 | `cat cdboot.img core.img > eltorito.img`，xorriso 改指向它 |
| 2 | 内核 `# CONFIG_FB is not set` | 没有 framebuffer console，内核与 initramfs 的所有输出无处可显示 → 纯黑 | 开启 `FB / FB_EFI / FB_VESA / FRAMEBUFFER_CONSOLE / DRM_FBDEV_EMULATION / DRM_SIMPLEDRM / SYSFB_SIMPLEFB` |
| 3 | overlay 的 upperdir 建在 initramfs 的 ramfs 上 | `switch_root` 会清空 initramfs，上层目录被删 → 根文件系统悬空，启动中途崩溃 | `/run` 先挂 tmpfs，再把承载 upper 的 tmpfs `mount --move` 到 `/run/qiuos-overlay` |
| 4 | 会话脚本调用 `chromium-browser`（rootfs 里并不存在），且没等 X 就绪 | 桌面永远起不来 | 改用 `google-chrome-stable`；轮询 `/tmp/.X11-unix/X0` 再启动；Xorg 走 `vt7`，失败时把日志打到 tty1 |

顺带加固：

- 介质探测从 4 个固定设备名扩展到 `/dev/sr* sd* vd* nvme*n* mmcblk*p*`，并按 `iso9660 → vfat → auto` 依次尝试
- GRUB 菜单改英文 + `gfxterm` + `unicode.pf2`（原中文菜单在 VGA 文本模式下是乱码）
- 内核参数去掉 `quiet splash`，改 `console=tty0 loglevel=6`，启动过程全程可见；安全模式带 `nomodeset`
- 增加「Debug: initramfs shell」菜单项（`break=premount` + `console=ttyS0`）
- 所有失败路径统一 `rescue()`：打印原因并落到 initramfs shell，不再无声卡死

**实测（QEMU 8.2.2 / TCG，BIOS 引导）**：GRUB 菜单 → 内核日志（1024×768）→ systemd 全部 target →
Xorg + Chrome kiosk → QIUOS 开机动画「欢迎」。截图见 `docs/screenshots/v015/`。


### 1. 暗夜极简视觉体系（v0.1.4 新增）

整体界面从「浅色 Fluent 玻璃」重构为**暗夜极简（Night Minimal）**：

| 令牌 | 值 | 用途 |
|------|-----|------|
| 底色 | `#05070B` → `#0B0F16` | 桌面 / 面板 / 窗口三层深度 |
| 分隔线 | `rgba(255,255,255,0.075)` | 全部 1px 细线，替代阴影分层 |
| 主文字 | `#E8EEF7` | 标题与主要信息 |
| 次文字 | `#98A4B6` / `#67717F` | 说明与弱提示 |
| 强调色 | `#7FB6F5` | 仅用于激活态与焦点，面积 < 5% |

- **纯色无渐变**：所有面板 `background-image: none`，玻璃质感只靠透明度 + 高斯模糊
- **壁纸重制**：`Theme/Picture/qiu-night.png`（2560×1440）近黑底 + 右上冷光 bloom + 左下深海蓝 +
  细颗粒抗色带，无网格、无线条、无渐变
- **Dock**：16px 圆角胶囊、38px 按钮、2px 运行指示线，图标 28px 圆角 7px 加 1px 描边
- **开始菜单 / 控制中心 / 通知中心**：统一 `rgba(9,12,18,0.9)` 面板、18px/16px 圆角、8px 栅格
- **小组件**：14 种 `w-*` 品牌渐变全部改为暗色玻璃；日历白卡、便签内阴影、天气蓝卡一并收敛
- **窗口**：单层 38px 标题栏 `#0D1118`，控制按钮 32×26，关闭键 hover 红；缩放亮线隐藏
- **登录 / 锁屏**：深黑背景 + 两层冷光晕（纯色 blur），白色主按钮，PIN 输入细灰边框
- **OOBE**：卡片 24px 圆角、背景遮罩改暗、欢迎页去掉外壳纵向居中；
  3 张 undraw 彩色插图替换为自绘线稿（语言/账户/密码）
- **默认值**：主题 `dark`、壁纸 `qiu-night`、Dock 固定 5 个应用、默认头像 `qiu-avatar.svg`
- **品牌收口**：全量替换 35 处 `Fluent OS` → `QIUOS`，终端提示符 `owner@fluentos` → `<user>@qiuos`，
  `uname` 输出与 ASCII 标志同步为 QIU/QIUOS
- **体验修复**：小组件加载加 8s 超时（离线不再永久「加载中」）；终端无后端时明确提示本地模式

### 2. 全 SVG 图标体系 + 开机界面 v2（v0.1.3 新增） + 开机界面 v2（v0.1.3 新增）

- **图标全部自绘为 SVG**：19 个应用图标 + `qiuos-logo(.dark).svg` + `qiu-fs` / `qiu-safe`
  统一规范：48×48 画布、11px 圆角深蓝底 `#0B1220`、科技蓝描边 `#38BDF8`、纯色无渐变
- **PNG 图标零残留**：删除 `Theme/Icon/App_icon/` 全部 19 个 PNG 与 2 个 logo PNG，
  同步清理资源清单 `resource-manifest.js` 中 21 条条目
- **历史数据兼容**：`normalizeIconPath` / `normalizeIcon` 自动把旧 `App_icon/*.png`
  记录迁移到 `svg/*.svg`，老用户升级不破图
- **开机界面重做**：量子轨道标志 + 双层脉冲光环 + 进度条（requestAnimationFrame
  驱动，按实际启动时长推进）+ 阶段状态文字（加载内核 → QIU Safe 网关 → 桌面环境）
- **品牌统一**：开机页与 OOBE 欢迎页统一为 `QIUOS` / `QIUOS Quantum`，欢迎页标题
  由渐变裁剪改为纯色深蓝

生成器可复现：`python3 scripts/gen_svg_icons.py`；迁移脚本：`scripts/migrate_icons_to_svg.py`


### 3. 多用户隔离（v0.1.1 新增）

取消独立的用户管理模块，改为 Web 桌面层的**真实账户隔离**：

- 每个用户拥有独立数据快照：settings / session / 文件系统 / 桌面布局 / 通知 / 应用使用记录
- 独立 PIN：登录时校验所选账户的 PIN，而非全局 PIN
- 用户切换：登录界面点「切换用户」选择账户 → 换入该用户数据快照 → 进入其专属桌面
- OOBE 完成时自动创建首个账户；后续账户可在登录界面切换
- 实现文件：`js/core/users.js`（Users 模块）+ 登录/OOBE 接入

### 4. OOBE 软件预装（v0.1.1 新增）

OOBE 最后一步「设置密码」页内嵌软件预装区：

- 可选：Python 3、Java (OpenJDK 17)、Go、Node.js、Git、编译工具链、curl、Vim
- 已安装软件自动识别并禁用勾选
- 通过 `provision` 服务（端口 8896）真实执行 `apt-get install`
- 沙箱演示为演练模式；ISO 内以 `QIUOS_PROVISION_LIVE=1` 真实安装
- 实现文件：`desktop/provision/server.py` + OOBE 前端调用

### 5. 桌面界面优化

- 主题覆盖层 `css/qiuos-theme.css`：暗夜极简令牌、细边框玻璃、纯色无渐变
- 登录用户选择器：深蓝黑玻璃卡片、SVG 头像、响应式网格

### 6. 统一真实后端 qiuosd（v0.1.2 新增）

前端所有系统操作走真实后端 `backend/server.py`（端口 8890），非模拟：

| API | 功能 |
|-----|------|
| `POST /api/exec` | 真实 shell 命令执行（经安全审计） |
| `POST /api/exec/confirm` | 敏感操作二次确认 |
| `GET/POST /api/fs/*` | 真实文件系统 list/read/write/mkdir/delete/rename（限定用户沙箱） |
| `GET /api/system/*` | 真实 uname / 进程列表 / kill |
| `GET /api/safe/*` | QIU Safe 统计 / 审计日志 / 规则 / 开关 |

- 终端命令（ls/pwd/python3/cat 等）真实转发后端执行，cwd 持久保持
- 「QIU 文件」应用直连后端真实 `/home/<user>`，支持新建/读写/删除
- LIVE 模式：`QIUOS_BACKEND_LIVE=1`（ISO 内已开启）；否则演练模式
- 路径穿越防护：所有文件操作限定在用户 home 沙箱内

### 7. QIU Safe For Linux（v0.1.2 新增）

系统级命令安全网关 `backend/qiu_safe.py`，在执行前审计每条命令：

| 防护类别 | 拦截示例 | 规则 |
|----------|----------|------|
| 防格机 | `mkfs.ext4 /dev/sda1`、`dd of=/dev/sda`、`fdisk` 写分区 | FMT-001~007 |
| 防恶意脚本 | `curl\|sh`、`base64\|bash`、反弹 shell、fork 炸弹 | MAL-001~008 |
| 防危险删除 | `rm -rf /`、删除 /etc /usr 等系统目录 | DEL-001~003 |
| 敏感操作确认 | `reboot`、`apt remove` | CNF-001~003（confirm） |

- 裁决：allow / block / confirm，附风险等级、命中规则、说明
- 所有命令写入审计日志（JSONL），可在「QIU Safe」桌面应用可视化查看
- 终端输入危险命令实时显示拦截提示；支持 `qiuos-safe` / `qiuos-safe audit` / `on|off` 命令
- 规则单元测试 14/14 通过

## 目录结构

```
QIUOS/
├── kernel/
│   ├── linux-6.12.119.tar.xz       # 内核源码包
│   └── linux-6.12.119/             # 解压源码（已编译）
├── rootfs/noble/                   # debootstrap 根文件系统（已集成组件）
├── desktop/
│   ├── FluentOS-On-Web/            # 桌面底座（已定制 + 多用户）
│   │   ├── js/core/users.js        # 多用户账户与隔离模块
│   │   └── css/qiuos-theme.css     # QIUOS 主题覆盖层
│   └── provision/                  # OOBE 软件预装服务
│       └── server.py               # 预装 API（apt 安装）
├── ime/                            # QIU IME 自研拼音输入法
│   ├── dict.js                     # 拼音词库
│   ├── engine.js                   # 输入引擎（候选/词频学习）
│   └── qiuime.js                   # UI 控制器
├── installer/                      # 自研图形安装程序
│   ├── server.py                   # 安装 API
│   └── index.html/css/js           # 4 步安装向导
├── scripts/                        # 构建与验证脚本
│   ├── build_iso.sh                # ISO 打包（GRUB 双引导）
│   ├── remove-third-party-apps.py  # 第三方清除（幂等）
│   ├── qiuos-session.sh            # ISO 开机会话脚本
│   ├── start_services.sh           # 一键启动各组件
│   └── verify_multiusers.py        # 多用户隔离验证
├── iso/                            # ISO 构建目录
└── docs/                           # 文档与验证截图
```

## 自研组件验证结果

| 组件 | 端口 | 验证结论 |
|------|------|----------|
| 桌面 + 多用户 | 8777 | 用户切换后文件/主题隔离正确，PIN 独立，零 JS 错误 |
| 统一真实后端 | 8890 | 真实 shell 执行、文件 CRUD、cd 持久、系统信息真实 |
| QIU Safe | 8890 | 21 条规则，14/14 单测通过，格机/恶意脚本全部拦截 |
| QIU Safe 应用 | — | 4 统计卡 + 规则列表 + 实时审计日志 |
| 终端 | — | 真实后端连接，`pwd` 返回真实路径，危险命令实时拦截 |
| QIU 文件 | — | 直连后端真实 /home，新建/读写/删除可用 |
| OOBE 预装 | 8896 | 8 个软件可选，勾选状态正确，API 调用链完整 |
| 输入法 | 8897 | 输入 `nihao` → 候选「你好」→ 选词成功 |
| 安装器 | 8899 | 真实扫描到 7 块磁盘，演练模式保护 |

## 安全设计

- **安装器**：默认 `DRY_RUN` 演练模式，设置 `QIUOS_INSTALL_LIVE=1` 才真实写盘
- **软件预装**：默认演练模式，`QIUOS_PROVISION_LIVE=1` 才真实 apt 安装（ISO 内已开启）
- **多用户隔离**：每个用户数据独立快照，PIN 校验隔离，切换即换入目标数据
- **输入法**：学习词频存 localStorage，数据本地化（随用户快照隔离）

## 复现命令

```bash
# 清除第三方应用（幂等）
python3.11 scripts/remove-third-party-apps.py

# 一键启动各组件
bash scripts/start_services.sh start

# 或单独启动
cd desktop/FluentOS-On-Web && python3.11 -m http.server 8777 --bind 127.0.0.1
cd desktop/provision && python3.11 -m uvicorn server:app --port 8896
cd ime          && python3.11 -m http.server 8897 --bind 127.0.0.1
cd installer    && python3.11 -m uvicorn server:app --port 8899

# 验证多用户隔离
python3.11 scripts/verify_multiusers.py

# 重新打包 ISO
bash scripts/build_iso.sh
```

## 下一步（可选）

1. 实机 QEMU/VirtualBox 启动验证 ISO
2. 扩充 OOBE 预装软件目录
3. 多用户主题个性化深度定制

---
*QIUOS - QIU 科技自制操作系统*
