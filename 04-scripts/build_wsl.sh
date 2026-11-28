#!/usr/bin/env bash
# QIUOS 0.2.0 WSL 全量构建：内核 6.12.119 + Ubuntu noble rootfs + Live ISO
#
# 用法（在 WSL 中，需 root）：
#   sudo bash build_wsl.sh all          # 全流程
#   sudo bash build_wsl.sh kernel       # 只编内核
#   sudo bash build_wsl.sh rootfs       # 只做 rootfs 基础包
#   sudo bash build_wsl.sh configure    # 重新应用 overlay/服务/壁纸
#   sudo bash build_wsl.sh iso          # 重新打包 ISO
#   sudo bash build_wsl.sh package      # 复制 ISO 到 Windows 源码包并写哈希
#
# 说明：
#   - 构建目录默认 /home/dev/qiuos-build（ext4，避免在 /mnt/f 上编译）
#   - 源码目录默认 /mnt/f/qiuso/QIUOS-src-0.1.7
#   - 可覆盖：SRC=... BUILD_ROOT=... JOBS=8 MIRROR=...
set -Eeuo pipefail

SRC="${SRC:-/mnt/f/qiuso/QIUOS-src-0.1.7}"
BUILD_ROOT="${BUILD_ROOT:-/home/dev/qiuos-build}"
TREE="$BUILD_ROOT/QIUOS"
KERNEL_DIR="$TREE/kernel/linux-6.12.119"
ROOTFS="$TREE/rootfs/noble"
STATE="$BUILD_ROOT/.state"
LOG="$BUILD_ROOT/build.log"
JOBS="${JOBS:-8}"
MIRROR="${MIRROR:-https://mirrors.tuna.tsinghua.edu.cn/ubuntu}"
UBUNTU_RELEASE="${UBUNTU_RELEASE:-noble}"
KVER="6.12.119"
VERSION="${VERSION:-0.2.0}"
ISO_NAME="QIUOS-${VERSION}.iso"
ISO_STAGE="$TREE/$ISO_NAME"

mkdir -p "$BUILD_ROOT" "$STATE"
exec > >(tee -a "$LOG") 2>&1

log()  { echo "[build $(date +%H:%M:%S)] $*"; }
die()  { echo "[build] 错误: $*" >&2; exit 1; }
need_root() { [ "$(id -u)" -eq 0 ] || die "请用 sudo 运行本脚本"; }
have_mark() { [ -f "$STATE/$1.done" ]; }
mark()      { touch "$STATE/$1.done"; }

CHROOT_MOUNTS=()
cleanup_chroot() {
  local m
  for m in "${CHROOT_MOUNTS[@]:-}"; do
    [ -n "$m" ] && umount -lf "$m" 2>/dev/null || true
  done
  CHROOT_MOUNTS=()
}
trap cleanup_chroot EXIT

qchroot() {
  chroot "$ROOTFS" /usr/bin/env -i \
    HOME=/root TERM=xterm LANG=C.UTF-8 LC_ALL=C.UTF-8 \
    DEBIAN_FRONTEND=noninteractive PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    "$@"
}

mount_chroot() {
  # 清理上次异常退出可能残留的挂载
  for m in "$ROOTFS/dev/pts" "$ROOTFS/dev" "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/run"; do
    umount -lf "$m" 2>/dev/null || true
  done
  mkdir -p "$ROOTFS"/dev "$ROOTFS"/dev/pts "$ROOTFS"/proc "$ROOTFS"/sys "$ROOTFS"/run
  mount --bind /dev "$ROOTFS/dev";      CHROOT_MOUNTS+=("$ROOTFS/dev")
  mount --bind /dev/pts "$ROOTFS/dev/pts"; CHROOT_MOUNTS+=("$ROOTFS/dev/pts")
  mount -t proc proc "$ROOTFS/proc";    CHROOT_MOUNTS+=("$ROOTFS/proc")
  mount -t sysfs sysfs "$ROOTFS/sys";   CHROOT_MOUNTS+=("$ROOTFS/sys")
  mount -t tmpfs tmpfs "$ROOTFS/run";   CHROOT_MOUNTS+=("$ROOTFS/run")
  rm -f "$ROOTFS/etc/resolv.conf"
  cp -f /etc/resolv.conf "$ROOTFS/etc/resolv.conf"
}

unmount_chroot() {
  cleanup_chroot
}

ensure_swap() {
  if ! swapon --show | grep -q '/swapfile'; then
    log "创建 8G swap 以支撑内核编译"
    fallocate -l 8G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=8192 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
  fi
}

stage_hostdeps() {
  need_root
  have_mark hostdeps && { log "宿主依赖已完成，跳过"; return; }
  export DEBIAN_FRONTEND=noninteractive
  log "安装宿主构建依赖"
  apt-get update
  apt-get install -y --no-install-recommends \
    debootstrap squashfs-tools xorriso grub-pc-bin grub-efi-amd64-bin grub2-common \
    mtools dosfstools rsync wget curl xz-utils zstd bc libssl-dev libelf-dev \
    libncurses-dev flex bison kmod cpio python3 python3-pil python3-numpy python3-pip \
    gcc make
  mark hostdeps
}

stage_tree() {
  need_root
  log "同步源码到构建树: $TREE"
  mkdir -p "$TREE"/kernel "$TREE"/rootfs "$TREE"/native-desktop "$TREE"/scripts
  rsync -a --delete "$SRC/02-native-desktop/qiuos-shell/" "$TREE/native-desktop/qiuos-shell/" \
    --exclude __pycache__ --exclude '*.pyc'
  rsync -a --delete "$SRC/01-backend/" "$TREE/backend/" \
    --exclude __pycache__ --exclude '*.pyc' --exclude '*.jsonl'
  rsync -a --delete "$SRC/04-scripts/" "$TREE/scripts/" --exclude __pycache__
  rsync -a --delete "$SRC/03-rootfs-overlay/" "$TREE/rootfs-overlay/"
mkdir -p "$TREE/qiupp"
rsync -a "$SRC/1.0/" "$TREE/qiupp/" --exclude build --exclude .workbuddy --exclude .git --exclude __pycache__
  chmod +x "$TREE/scripts/"*.sh 2>/dev/null || true
  chmod +x "$TREE/rootfs-overlay/usr/local/bin/"* 2>/dev/null || true
}

stage_kernel() {
  need_root
  if have_mark kernel && [ -f "$KERNEL_DIR/arch/x86/boot/bzImage" ] && [ -f "$KERNEL_DIR/System.map" ]; then
    log "内核已构建，跳过"; return
  fi
  mkdir -p "$TREE/kernel"
  if [ ! -d "$KERNEL_DIR" ]; then
    local tar="$TREE/kernel/linux-$KVER.tar.xz"
    [ -f "$tar" ] || { log "下载 Linux $KVER"; wget -c -O "$tar" "https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-$KVER.tar.xz"; }
    log "解压内核源码"
    tar -xf "$tar" -C "$TREE/kernel"
  fi
  log "应用 QIUOS 内核配置"
  cp "$SRC/05-kernel-config/qiuos-kernel-6.12.119.config" "$KERNEL_DIR/.config"
  (
    cd "$KERNEL_DIR"
    make olddefconfig
    # GCC 13 下关闭 -Werror，避免个别告警中断构建
    scripts/config --file .config --disable WERROR 2>/dev/null || true
    make olddefconfig
    log "编译内核 bzImage + modules (-j$JOBS)"
    make -j"$JOBS" bzImage modules
  )
  mark kernel
  log "内核编译完成: $(ls -lh "$KERNEL_DIR/arch/x86/boot/bzImage" | awk '{print $5}')"
}

stage_rootfs() {
  need_root
  if have_mark rootfs && [ -x "$ROOTFS/bin/bash" ] && [ -f "$ROOTFS/etc/os-release" ]; then
    log "rootfs 基础包已存在，跳过"; return
  fi
  log "debootstrap Ubuntu $UBUNTU_RELEASE -> $ROOTFS"
  for m in "$ROOTFS/dev/pts" "$ROOTFS/dev" "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/run"; do
    umount -lf "$m" 2>/dev/null || true
  done
  rm -rf "$ROOTFS"
  mkdir -p "$ROOTFS"
  debootstrap --arch=amd64 --variant=minbase \
    --components=main,restricted,universe,multiverse \
    --include=ca-certificates,apt-utils,dbus,locales \
    "$UBUNTU_RELEASE" "$ROOTFS" "$MIRROR"

  rm -f "$ROOTFS/etc/apt/sources.list"
  cat > "$ROOTFS/etc/apt/sources.list" <<EOF
deb $MIRROR $UBUNTU_RELEASE main restricted universe multiverse
deb $MIRROR $UBUNTU_RELEASE-updates main restricted universe multiverse
deb $MIRROR $UBUNTU_RELEASE-backports main restricted universe multiverse
deb $MIRROR $UBUNTU_RELEASE-security main restricted universe multiverse
EOF
  rm -f "$ROOTFS"/etc/apt/sources.list.d/*

  mount_chroot
  cat > "$ROOTFS/tmp/qiu-preseed" <<'EOF'
d-i debian-installer/locale string en_US.UTF-8
d-i console-setup/ask_detect boolean false
d-i keyboard-configuration/layoutcode string us
d-i keyboard-configuration/xkb-keymap select us
d-i time/zone string Asia/Shanghai
d-i tzdata/Areas select Asia
d-i tzdata/Zones/Asia select Shanghai
d-i locales/default_environment_locale select zh_CN.UTF-8
d-i locales/locales_to_be_generated multiselect zh_CN.UTF-8 UTF-8, en_US.UTF-8 UTF-8
EOF
  qchroot debconf-set-selections /tmp/qiu-preseed
  qchroot apt-get update

  log "安装桌面/网络/安装器运行依赖（约 1.5-2.5GB）"
  qchroot apt-get install -y \
    systemd-sysv dbus dbus-x11 sudo passwd adduser \
    locales tzdata keyboard-configuration console-setup \
    xorg xinit xserver-xorg xserver-xorg-video-all xserver-xorg-input-all xserver-xorg-legacy \
    x11-xkb-utils x11-utils kbd \
    openbox xcompmgr \
    python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0 \
    gir1.2-pango-1.0 gir1.2-atk-1.0 gir1.2-glib-2.0 \
    librsvg2-common fontconfig fonts-noto-cjk fonts-noto-mono fonts-dejavu-core fonts-liberation \
    python3-fastapi python3-uvicorn python3-pip python3-venv \
    busybox-static \
    bluez rfkill wpasupplicant iw iproute2 isc-dhcp-client \
    kmod util-linux e2fsprogs dosfstools parted gdisk squashfs-tools rsync tar curl wget ca-certificates \
    grub-common grub2-common grub-pc-bin grub-efi-amd64-bin mtools efibootmgr os-prober \
    linux-firmware firmware-linux-free firmware-linux-nonfree wireless-tools \
    mesa-utils libgl1-mesa-dri \
    xdg-utils desktop-file-utils shared-mime-info hicolor-icon-theme adwaita-icon-theme \
    pciutils usbutils build-essential python3-dev python3-venv openjdk-17-jdk-headless git

  log "生成 locale"
  qchroot locale-gen zh_CN.UTF-8 en_US.UTF-8 || true
  echo 'LANG=zh_CN.UTF-8' > "$ROOTFS/etc/default/locale"
  ln -sf /usr/share/zoneinfo/Asia/Shanghai "$ROOTFS/etc/localtime"

  log "保留开发包 deb 到离线商店缓存"
mkdir -p "$ROOTFS/opt/qiuos/store/debs"
cp -f "$ROOTFS"/var/cache/apt/archives/*.deb "$ROOTFS/opt/qiuos/store/debs/" 2>/dev/null || true
qchroot apt-get clean
  rm -rf "$ROOTFS/var/lib/apt/lists"/* "$ROOTFS/tmp"/* 2>/dev/null || true
  unmount_chroot
  mark rootfs
  log "rootfs 基础包完成"
}

stage_qiupp() {
 need_root
 [ -f "$TREE/qiupp/build.sh" ] || die "QIU++ 源码未同步，请先运行 tree 阶段"
 log "编译 QIU++ Linux 版编译器（仅 C 后端）"
 (
 cd "$TREE/qiupp"
 bash build.sh linux
 )
 [ -x "$TREE/qiupp/build/qiuc" ] || die "qiuc 编译失败"
 log "安装 qiuc 到 rootfs"
 install -d -m 0755 "$ROOTFS/opt/qiuos/qiu/bin" "$ROOTFS/opt/qiuos/qiu/examples"
 install -m 0755 "$TREE/qiupp/build/qiuc" "$ROOTFS/opt/qiuos/qiu/bin/qiuc"
 install -m 0644 "$TREE"/qiupp/examples/*.qiu "$ROOTFS/opt/qiuos/qiu/examples/" 2>/dev/null || true
 ln -sf /opt/qiuos/qiu/bin/qiuc "$ROOTFS/usr/local/bin/qiuc"
 log "qiuc 安装完成"
}

stage_configure() {
  need_root
  [ -x "$ROOTFS/bin/bash" ] || die "rootfs 不存在，请先运行 rootfs 阶段"
  log "应用 QIUOS overlay"
  rsync -a "$TREE/rootfs-overlay/" "$ROOTFS/"
  install -m 0755 "$TREE/scripts/qiuos-session.sh" "$ROOTFS/usr/local/bin/qiuos-session.sh"
  install -m 0755 "$TREE/rootfs-overlay/usr/local/bin/qiu-persist" "$ROOTFS/usr/local/bin/qiu-persist"
  install -m 0755 "$TREE/rootfs-overlay/usr/local/bin/qiu-install" "$ROOTFS/usr/local/bin/qiu-install"
  install -m 0755 "$TREE/rootfs-overlay/usr/local/bin/qiu-update" "$ROOTFS/usr/local/bin/qiu-update"
  chmod +x "$ROOTFS/usr/local/bin/"* 2>/dev/null || true
  # QIU Safe 系统级兜底：让所有交互式 bash（含 xterm 非登录 shell）加载拦截钩子
 for rc in "$ROOTFS/etc/bash.bashrc" "$ROOTFS/root/.bashrc" "$ROOTFS/etc/skel/.bashrc"; do
 if [ -f "$rc" ]; then
 grep -q "qiu-safe-guard.sh" "$rc" || printf "\n# QIU Safe 危险命令拦截兜底\n[ -r /etc/profile.d/qiu-safe-guard.sh ] && . /etc/profile.d/qiu-safe-guard.sh\n" >> "$rc"
 fi
 done

 mkdir -p "$ROOTFS/opt/qiuos/shell" "$ROOTFS/opt/qiuos/backend" \
           "$ROOTFS/var/lib/qiuos" "$ROOTFS/var/log/qiuos"

  log "生成桌面壁纸"
  python3 - "$ROOTFS/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture" <<'PY'
import os, sys
from PIL import Image, ImageDraw, ImageFilter, ImageChops
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
W, H = 2560, 1440
base = Image.new("RGB", (W, H), (6, 9, 14))
glow = Image.new("RGB", (W, H), (0, 0, 0))
d = ImageDraw.Draw(glow)
blooms = [
    (1950, 280, 780, 620, (46, 96, 160), 120),
    (420, 1180, 700, 560, (28, 84, 92), 90),
    (1280, 720, 900, 700, (34, 54, 110), 70),
]
for cx, cy, rx, ry, color, alpha in blooms:
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=tuple(int(c * alpha / 255) for c in color))
    glow = ImageChops.add(glow, layer)
glow = glow.filter(ImageFilter.GaussianBlur(220))
img = ImageChops.add(base, glow)
img.save(os.path.join(out, "qiu-night.png"), "PNG")
img.copy().save(os.path.join(out, "Fluent-1.png"), "PNG")
img.copy().save(os.path.join(out, "Fluent-3.jpg"), "JPEG", quality=92)
img.copy().save(os.path.join(out, "Fluent-5.png"), "PNG")
print("wallpapers ->", out)
PY

  mount_chroot
  log "启用 QIUOS 会话与 tty1 自动登录"
  qchroot systemctl enable qiuos-desktop.service || true
  qchroot systemctl enable getty@tty1.service || true
  qchroot systemctl set-default multi-user.target || true
  qchroot systemctl disable lightdm.service 2>/dev/null || true
  rm -f "$ROOTFS/etc/systemd/system/display-manager.service"
  qchroot fc-cache -f >/dev/null 2>&1 || true
  qchroot ldconfig || true
  : > "$ROOTFS/etc/machine-id"
  unmount_chroot
  log "overlay/服务/壁纸配置完成"
}

stage_iso() {
  need_root
  [ -f "$KERNEL_DIR/arch/x86/boot/bzImage" ] || die "内核未编译"
  [ -x "$ROOTFS/bin/bash" ] || die "rootfs 不存在"
  # 打包前确保没有残留挂载被 squashfs 收进去
  for m in "$ROOTFS/dev/pts" "$ROOTFS/dev" "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/run"; do
    umount -lf "$m" 2>/dev/null || true
  done
  log "开始打包 Live ISO"
  bash "$TREE/scripts/build_iso.sh"
  log "ISO 输出: $ISO_STAGE"
}

stage_package() {
  need_root
  local iso="$ISO_STAGE"
  [ -f "$iso" ] || die "ISO 不存在: $iso"
  mkdir -p "$SRC/out"
  log "复制 ISO 到 Windows 源码包（约 1GB）"
  cp -f "$iso" "$SRC/out/$ISO_NAME"
  ( cd "$SRC/out" && sha256sum "$ISO_NAME" > "$ISO_NAME.sha256" )
  cp -f "$SRC/out/$ISO_NAME.sha256" "$SRC/ISO-SHA256.txt"
  log "完成: $SRC/out/$ISO_NAME"
  cat "$SRC/out/$ISO_NAME.sha256"
}

main() {
  case "${1:-all}" in
    hostdeps)  stage_hostdeps ;;
    tree)      stage_tree ;;
    kernel)    stage_kernel ;;
    rootfs)    stage_rootfs ;;
    qiupp) stage_qiupp ;;
    configure) stage_configure ;;
    iso)       stage_iso ;;
    package)   stage_package ;;
    all)
      stage_hostdeps
      ensure_swap
      stage_tree
      stage_kernel
      stage_rootfs
      stage_qiupp
      stage_configure
      stage_iso
      stage_package
      ;;
    *) die "未知阶段: ${1:-}（hostdeps|tree|kernel|rootfs|qiupp|configure|iso|package|all）" ;;
  esac
}

main "$@"
