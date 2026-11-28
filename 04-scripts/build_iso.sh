#!/usr/bin/env bash
# QIUOS ISO 构建脚本
# 内核 + rootfs(squashfs) + 自研组件 -> 可启动 Live ISO (BIOS + UEFI)
set -e

BASE="$(cd "$(dirname "$0")/.." && pwd)"
KERNEL_DIR="$BASE/kernel/linux-6.12.119"
ROOTFS="$BASE/rootfs/noble"
ISO_DIR="$BASE/iso"
BUILD="$ISO_DIR/build"
KVER="6.12.119"
VERSION="0.2.0"
ISO_OUT="$BASE/QIUOS-${VERSION}.iso"

echo "=== [1/9] 清理构建目录 ==="
rm -rf "$BUILD" && mkdir -p "$BUILD"/{boot/grub,live,EFI/BOOT}

echo "=== [2/9] 复制内核 ==="
cp "$KERNEL_DIR/arch/x86/boot/bzImage" "$BUILD/live/vmlinuz"
cp "$KERNEL_DIR/System.map" "$BUILD/live/System.map-$KVER" 2>/dev/null || true

echo "=== [2b/9] 安装驱动模块并重建依赖 ==="
make -C "$KERNEL_DIR" modules_install INSTALL_MOD_PATH="$ROOTFS" INSTALL_MOD_STRIP=1 > /tmp/modinstall.log 2>&1 \
  || { echo "模块安装失败，见 /tmp/modinstall.log" >&2; tail -20 /tmp/modinstall.log; exit 1; }
depmod -b "$ROOTFS" "$KVER" 2>&1 | tail -2 || true
MODCOUNT=$(find "$ROOTFS/lib/modules/$KVER" -name "*.ko*" | wc -l)
echo "模块数量: $MODCOUNT"
if [ "$MODCOUNT" -lt 60 ]; then echo "模块数量异常偏少（$MODCOUNT），驱动未正确编入" >&2; exit 1; fi
# 关键驱动抽查
for m in iwlwifi amdgpu nouveau i915 btusb rtw88_core rtw88_pci ath11k ath10k_pci mt76_connac_lib brcmfmac; do
  if ! find "$ROOTFS/lib/modules/$KVER" -name "${m}.ko*" | grep -q .; then
    echo "警告: 关键模块缺失 $m" >&2
  fi
done

echo "=== [2c/9] 同步原生桌面与版本信息 ==="
mkdir -p "$ROOTFS/opt/qiuos/shell" "$ROOTFS/opt/qiuos/backend"
rsync -a --delete "$BASE/native-desktop/qiuos-shell/" "$ROOTFS/opt/qiuos/shell/" \
  --exclude __pycache__ --exclude "*.pyc"
rsync -a --delete "$BASE/backend/" "$ROOTFS/opt/qiuos/backend/" \
  --exclude __pycache__ --exclude "*.pyc" --exclude "*.jsonl"
chmod +x "$ROOTFS/opt/qiuos/shell/shell.py" "$ROOTFS/opt/qiuos/shell/oobe.py"
cp -a "$BASE/scripts/qiuos-session.sh" "$ROOTFS/usr/local/bin/qiuos-session.sh"

# 持久化 / 安装 / 更新工具（源码包 overlay 目录；兼容原工程 rootfs-overlay 布局）
for ov in "$BASE/rootfs-overlay" "$BASE/03-rootfs-overlay"; do
  if [ -f "$ov/usr/local/bin/qiu-persist" ]; then
    install -m 0755 "$ov/usr/local/bin/qiu-persist" "$ROOTFS/usr/local/bin/qiu-persist"
    for tool in qiu-install qiu-update; do
      if [ -f "$ov/usr/local/bin/$tool" ]; then
        install -m 0755 "$ov/usr/local/bin/$tool" "$ROOTFS/usr/local/bin/$tool"
      fi
    done
    echo "持久化 / 安装 / 更新工具已安装"
    break
  fi
done
mkdir -p "$ROOTFS/etc" "$ROOTFS/var/lib/qiuos" "$ROOTFS/var/log/qiuos"
cat > "$ROOTFS/etc/qiuos-release" <<RELEOF
NAME="QIUOS"
VERSION="$VERSION"
PRETTY_NAME="QIUOS $VERSION"
KERNEL="$KVER"
BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
RELEOF
cat > "$ROOTFS/etc/issue" <<'ISSUEEOF'
QIUOS $VERSION \n \l
ISSUEEOF
cat > "$ROOTFS/etc/issue.net" <<ISSUEEOF
QIUOS $VERSION
ISSUEEOF
echo "原生桌面与版本信息已同步"

echo "=== [3/9] 生成 initramfs ==="
# 下载/复用 busybox-static 作为 initramfs 基础
BUSYBOX_SRC="$ROOTFS/bin/busybox"
if [ ! -f "$BUSYBOX_SRC" ]; then
  BUSYBOX_SRC="$(which busybox)"
fi
mkdir -p "$BUILD/initramfs"/{bin,sbin,proc,sys,dev,newroot,newroot-ro,mnt,run,lib,lib64,tmp}
cp "$BUSYBOX_SRC" "$BUILD/initramfs/bin/busybox"
for c in sh mount umount mkdir switch_root sleep echo cat ls rm losetup grep sed readlink head; do
  ln -sf busybox "$BUILD/initramfs/bin/$c"
done

# busybox-static 未启用 blkid applet；复制 util-linux blkid 及动态库，
# 否则持久化分区（LABEL=QIUOS-PERSIST）与 root=UUID= 无法解析。
BLKID_BIN="$(command -v blkid || true)"
if [ -n "$BLKID_BIN" ]; then
  cp -L "$BLKID_BIN" "$BUILD/initramfs/bin/blkid"
  chmod +x "$BUILD/initramfs/bin/blkid"
  ldd "$BLKID_BIN" 2>/dev/null | awk '{print $3}' | grep '^/' | while read -r lib; do
    mkdir -p "$BUILD/initramfs$(dirname "$lib")"
    cp -L "$lib" "$BUILD/initramfs$lib"
  done
  LOADER="$(ldd "$BLKID_BIN" 2>/dev/null | awk '/ld-linux/{print $1}' | head -n1)"
  if [ -n "$LOADER" ] && [ -e "$LOADER" ]; then
    mkdir -p "$BUILD/initramfs$(dirname "$LOADER")"
    cp -L "$LOADER" "$BUILD/initramfs$LOADER"
  fi
fi
cat > "$BUILD/initramfs/init" <<'INITEOF'
#!/bin/sh
# QIUOS initramfs: 定位 Live 介质 -> 挂载 squashfs -> overlay 可写根 -> switch_root
PATH=/bin:/sbin:/usr/bin:/usr/sbin
export PATH

log() { echo "QIUOS: $*"; }

rescue() {
    echo ""
    echo "QIUOS 启动失败: $1"
    echo "已进入 initramfs 紧急 shell。可执行: cat /proc/mounts / poweroff -f"
    exec /bin/sh
}

/bin/mount -t proc none /proc 2>/dev/null
/bin/mount -t sysfs none /sys 2>/dev/null

# 调试入口：GRUB 传 break=premount 时停在 initramfs shell
case " $(cat /proc/cmdline 2>/dev/null) " in
    *" break=premount "*) rescue "手动进入 initramfs 调试 shell（break=premount）" ;;
esac
/bin/mount -t devtmpfs none /dev 2>/dev/null || /bin/mount -t tmpfs none /dev 2>/dev/null

mkdir -p /mnt /newroot-ro /newroot /overlay

# ---------- 磁盘安装模式：内核参数带 root= 时直接挂真实根分区 ----------
ROOTARG=""
for a in $(cat /proc/cmdline 2>/dev/null); do
    case "$a" in root=*) ROOTARG="${a#root=}" ;; esac
done

# ---------- 持久化参数：persistence / persistence=LABEL=... / persistence=UUID=... / persistence=/dev/... ----------
PERSIST_REQ=0
PERSIST_ARG=""
for a in $(cat /proc/cmdline 2>/dev/null); do
    case "$a" in
        persistence)   PERSIST_REQ=1 ;;
        persistence=*) PERSIST_REQ=1; PERSIST_ARG="${a#persistence=}" ;;
    esac
done

resolve_root() {
    arg="$1"
    case "$arg" in
        UUID=*)     blkid -U "${arg#UUID=}" ;;
        PARTUUID=*) blkid -t PARTUUID="${arg#PARTUUID=}" -o device ;;
        LABEL=*)    blkid -L "${arg#LABEL=}" ;;
        /dev/*)     echo "$arg" ;;
        *)          echo "" ;;
    esac
}

if [ -n "$ROOTARG" ] && [ "$ROOTARG" != "/dev/ram0" ]; then
    RDEV=$(resolve_root "$ROOTARG")
    [ -n "$RDEV" ] || RDEV="$ROOTARG"
    if [ -b "$RDEV" ]; then
        log "磁盘根设备: $RDEV (root=$ROOTARG)"
        /bin/mount -t auto -o ro "$RDEV" /newroot 2>/dev/null \
            || /bin/mount -t ext4 -o ro "$RDEV" /newroot 2>/dev/null
        if [ -x /newroot/sbin/init ] || [ -x /newroot/usr/lib/systemd/systemd ]; then
            # 可写重挂（systemd 会自己 remount-rw，这里先只读切入）
            for d in dev proc sys; do
                /bin/mkdir -p "/newroot/$d"
                /bin/mount --move "/$d" "/newroot/$d" 2>/dev/null || true
            done
            log "切换到磁盘系统..."
            exec /bin/switch_root /newroot /sbin/init
        fi
        /bin/umount /newroot 2>/dev/null
        log "磁盘根不可用，回退 Live 模式"
    else
        log "root=$ROOTARG 无法解析，回退 Live 模式"
    fi
fi

log "查找 Live 介质..."
MEDIA=""
for dev in /dev/sr* /dev/sd* /dev/vd* /dev/nvme*n* /dev/mmcblk*p* /dev/hd*; do
    [ -b "$dev" ] || continue
    for fs in iso9660 vfat auto; do
        if /bin/mount -t "$fs" -o ro "$dev" /mnt 2>/dev/null; then
            if [ -f /mnt/live/filesystem.squashfs ]; then
                MEDIA="$dev"
                log "介质: $dev ($fs)"
                break 3
            fi
            /bin/umount /mnt 2>/dev/null
        fi
    done
done
[ -n "$MEDIA" ] || rescue "未找到 /live/filesystem.squashfs，U 盘镜像可能不完整"

log "挂载 squashfs..."
/bin/mount -t squashfs -o ro /mnt/live/filesystem.squashfs /newroot-ro 2>/dev/null \
    || rescue "squashfs 挂载失败（镜像损坏或内核缺少 SQUASHFS）"

# ---------- 持久化存储：优先专用分区，其次启动介质上的镜像文件 ----------
PERSIST_DIR=""
PERSIST_MODE="tmpfs"
PERSIST_DEV=""

find_persist_device() {
    for dev in /dev/sd* /dev/vd* /dev/nvme*n* /dev/mmcblk*p* /dev/hd* /dev/sr*; do
        [ -b "$dev" ] || continue
        info=$(blkid "$dev" 2>/dev/null)
        case "$info" in
            *'LABEL="QIUOS-PERSIST"'*) echo "$dev"; return 0 ;;
        esac
    done
    return 1
}

resolve_persist_arg() {
    case "$1" in
        LABEL=*) blkid -t "LABEL=${1#LABEL=}" -o device 2>/dev/null | head -n1 ;;
        UUID=*)  blkid -U "${1#UUID=}" 2>/dev/null ;;
        /dev/*)  echo "$1" ;;
        "")      ;;
        *)       blkid "$1" 2>/dev/null | sed -n 's/^\([^:]*\):.*/\1/p' | head -n1 ;;
    esac
}

if [ "$PERSIST_REQ" = "1" ]; then
    if [ -n "$PERSIST_ARG" ]; then
        PERSIST_DEV=$(resolve_persist_arg "$PERSIST_ARG")
    else
        PERSIST_DEV=$(find_persist_device)
    fi
    if [ -n "$PERSIST_DEV" ] && [ -b "$PERSIST_DEV" ]; then
        /bin/mkdir -p /persist
        if /bin/mount -t auto -o rw "$PERSIST_DEV" /persist 2>/dev/null; then
            PERSIST_DIR=/persist
            PERSIST_MODE=disk
            log "持久化分区已挂载: $PERSIST_DEV"
        else
            log "警告: 持久化分区无法挂载: $PERSIST_DEV"
        fi
    fi
    # 回退：启动介质根目录的 qiuos-persist.img（loop 挂载）
    if [ -z "$PERSIST_DIR" ]; then
        for img in /mnt/qiuos-persist.img /mnt/live/qiuos-persist.img /mnt/persistence/qiuos-persist.img; do
            [ -f "$img" ] || continue
            /bin/mount -o remount,rw /mnt 2>/dev/null || true
            LOOPDEV=$(losetup -f 2>/dev/null)
            if [ -n "$LOOPDEV" ] && losetup "$LOOPDEV" "$img" 2>/dev/null; then
                /bin/mkdir -p /persist
                if /bin/mount -t ext4 -o rw "$LOOPDEV" /persist 2>/dev/null; then
                    PERSIST_DIR=/persist
                    PERSIST_MODE=file
                    log "持久化镜像已挂载: $img ($LOOPDEV)"
                    break
                fi
                losetup -d "$LOOPDEV" 2>/dev/null || true
            fi
            /bin/mkdir -p /persist
            if /bin/mount -t ext4 -o loop,rw "$img" /persist 2>/dev/null; then
                PERSIST_DIR=/persist
                PERSIST_MODE=file
                log "持久化镜像已挂载: $img"
                break
            fi
        done
    fi
    if [ -n "$PERSIST_DIR" ]; then
        /bin/mkdir -p "$PERSIST_DIR/qiuos/upper" "$PERSIST_DIR/qiuos/work"
        # 非正常关机可能在 work 留下临时文件，overlay 要求 workdir 干净
        rm -rf "$PERSIST_DIR/qiuos/work"/* "$PERSIST_DIR/qiuos/work"/.[!.]* 2>/dev/null || true
        echo "qiuos-persistence" > "$PERSIST_DIR/qiuos/.qiuos-persist" 2>/dev/null || true
    else
        log "未找到持久化存储（QIUOS-PERSIST 分区或 qiuos-persist.img），本次使用临时 overlay"
    fi
else
    log "未启用持久化（内核参数缺少 persistence），本次使用临时 overlay"
fi

log "建立可写 overlay..."
if [ -n "$PERSIST_DIR" ]; then
    UPPER="$PERSIST_DIR/qiuos/upper"
    WORK="$PERSIST_DIR/qiuos/work"
else
    /bin/mount -t tmpfs -o mode=0755 tmpfs /overlay 2>/dev/null || rescue "tmpfs 挂载失败"
    /bin/mkdir -p /overlay/upper /overlay/work
    UPPER=/overlay/upper
    WORK=/overlay/work
fi

if /bin/mount -t overlay overlay \
      -o "lowerdir=/newroot-ro,upperdir=$UPPER,workdir=$WORK" /newroot 2>/dev/null; then
    log "overlay 可写根已就绪（持久化: $PERSIST_MODE）"
    # /run 先挂 tmpfs，systemd 见到已是挂载点就不再覆盖；upper 放在它下面才不会在 switch_root 时丢失
    /bin/mkdir -p /newroot/run
    /bin/mount -t tmpfs -o mode=0755 tmpfs /newroot/run 2>/dev/null || log "警告: /run tmpfs 未挂载"
    /bin/mkdir -p /newroot/run/qiuos
    if [ -n "$PERSIST_DIR" ]; then
        /bin/mkdir -p /newroot/run/qiuos/persist
        if ! /bin/mount -o move "$PERSIST_DIR" /newroot/run/qiuos/persist 2>/dev/null; then
            /bin/mount --move "$PERSIST_DIR" /newroot/run/qiuos/persist 2>/dev/null \
                || log "警告: 持久化挂载点迁移失败（仍可读写）"
        fi
        if [ "$PERSIST_MODE" = "file" ]; then
            # 镜像文件所在介质也要保留，loop 设备后端仍在
            /bin/mkdir -p /newroot/run/qiuos/media
            if ! /bin/mount -o move /mnt /newroot/run/qiuos/media 2>/dev/null; then
                /bin/mount --move /mnt /newroot/run/qiuos/media 2>/dev/null || true
            fi
        fi
    else
        /bin/mkdir -p /newroot/run/qiuos-overlay
        if ! /bin/mount -o move /overlay /newroot/run/qiuos-overlay 2>/dev/null; then
            /bin/mount --move /overlay /newroot/run/qiuos-overlay 2>/dev/null \
                || rescue "overlay 挂载点迁移失败"
        fi
    fi
    echo "$PERSIST_MODE" > /newroot/run/qiuos/persistence 2>/dev/null || true
else
    log "overlay 不可用，回退为只读根"
    /bin/mount --move /newroot-ro /newroot 2>/dev/null || rescue "只读根挂载失败"
fi

[ -x /newroot/sbin/init ] || rescue "目标根缺少 /sbin/init"

for d in dev proc sys; do
    /bin/mkdir -p "/newroot/$d"
    /bin/mount --move "/$d" "/newroot/$d" 2>/dev/null || true
done

log "切换到真实系统..."
exec /bin/switch_root /newroot /sbin/init
INITEOF
chmod +x "$BUILD/initramfs/init"
(cd "$BUILD/initramfs" && find . | cpio -o -H newc 2>/dev/null | gzip -9 > "$BUILD/live/initrd.img")
echo "initramfs: $(ls -lh "$BUILD/live/initrd.img" | awk '{print $5}')"

# qiu-install 会从 Live 系统的 /boot 读取内核与 initramfs 部署到目标磁盘
mkdir -p "$ROOTFS/boot"
cp -f "$BUILD/live/vmlinuz" "$ROOTFS/boot/vmlinuz"
cp -f "$BUILD/live/initrd.img" "$ROOTFS/boot/initrd.img"
echo "内核与 initramfs 已同步到 rootfs /boot（供 qiu-install 部署）"

echo "=== [4/9] 校验原生桌面依赖 ==="
for f in \
  "$ROOTFS/opt/qiuos/shell/shell.py" \
  "$ROOTFS/opt/qiuos/shell/theme.py" \
  "$ROOTFS/opt/qiuos/shell/apps/terminal.py" \
  "$ROOTFS/opt/qiuos/shell/apps/file_manager.py" \
  "$ROOTFS/opt/qiuos/shell/apps/installer.py" \
  "$ROOTFS/opt/qiuos/qiu/bin/qiuc" \
  "$ROOTFS/usr/local/bin/qiuc" \
  "$ROOTFS/usr/local/bin/qiu-install" \
  "$ROOTFS/usr/lib/x86_64-linux-gnu/girepository-1.0/Gtk-3.0.typelib" \
  "$ROOTFS/usr/lib/x86_64-linux-gnu/girepository-1.0/Gdk-3.0.typelib" \
  "$ROOTFS/usr/local/bin/qiuos-session.sh"; do
  if [ ! -e "$f" ]; then echo "缺少原生桌面依赖: $f" >&2; exit 1; fi
done
echo "原生桌面依赖校验通过（GTK3 typelib + shell + qiuosd）"

echo "=== [4b/9] 打包 rootfs 为 squashfs ==="
mksquashfs "$ROOTFS" "$BUILD/live/filesystem.squashfs" -noappend \
  -comp zstd -Xcompression-level 19 -b 1M -no-progress 2>&1 | tail -3
echo "squashfs: $(ls -lh "$BUILD/live/filesystem.squashfs" | awk '{print $5}')"

echo "=== [5/9] GRUB 配置 ==="
cat > "$BUILD/boot/grub/grub.cfg" <<GRUBEOF
set timeout=10
set default=0

# 串口同步输出（BIOS 调试用；失败则忽略）
serial --unit=0 --speed=115200
terminal_input console serial
terminal_output console serial

# 图形终端 + Unicode 字体（避免中文/特殊字符乱码）
if loadfont $prefix/fonts/unicode.pf2; then
    set gfxmode=auto
    set gfxpayload=keep
    insmod all_video
    insmod gfxterm
    terminal_output gfxterm
fi

# 内核与 initrd 在 ISO9660 上；UEFI 引导时 $root 是 EFI FAT 分区，需要切回光盘
search --no-floppy --file --set=root /live/vmlinuz

menuentry "QIUOS $VERSION  (Linux 6.12.119 LTS · 自动持久化)" {
    linux /live/vmlinuz boot=live console=tty0 loglevel=6 persistence
    initrd /live/initrd.img
}
menuentry "QIUOS $VERSION  -  临时模式（不保存更改）" {
    linux /live/vmlinuz boot=live console=tty0 loglevel=6
    initrd /live/initrd.img
}
menuentry "QIUOS $VERSION  -  Safe graphics (nomodeset, 持久化)" {
    linux /live/vmlinuz boot=live console=tty0 loglevel=6 nomodeset persistence
    initrd /live/initrd.img
}
menuentry "QIUOS $VERSION  -  Debug: initramfs shell (serial)" {
    linux /live/vmlinuz boot=live console=tty0 console=ttyS0,115200 loglevel=7 break=premount
    initrd /live/initrd.img
}
GRUBEOF
cp "$BUILD/boot/grub/grub.cfg" "$BUILD/EFI/BOOT/grub.cfg"

echo "=== [6/9] GRUB 引导镜像 ==="
# BIOS (i386-pc) —— 注意: i386-pc 无 squashfs.mod（squashfs 由内核处理）
# 模块目录与字体（供 insmod / gfxterm / loadfont 使用）
mkdir -p "$BUILD/boot/grub/i386-pc" "$BUILD/EFI/BOOT/x86_64-efi" \
         "$BUILD/boot/grub/fonts" "$BUILD/EFI/BOOT/fonts"
cp /usr/lib/grub/i386-pc/*.mod /usr/lib/grub/i386-pc/*.lst "$BUILD/boot/grub/i386-pc/" 2>/dev/null || true
cp /usr/lib/grub/x86_64-efi/*.mod /usr/lib/grub/x86_64-efi/*.lst "$BUILD/EFI/BOOT/x86_64-efi/" 2>/dev/null || true
cp /usr/share/grub/unicode.pf2 "$BUILD/boot/grub/fonts/" 2>/dev/null || true
cp /usr/share/grub/unicode.pf2 "$BUILD/EFI/BOOT/fonts/" 2>/dev/null || true

if grub-mkimage -O i386-pc -o "$BUILD/boot/grub/core.img" \
    -p /boot/grub biosdisk iso9660 serial terminal normal linux minicmd \
    all_video video vbe gfxterm font gfxmenu png gzio part_msdos part_gpt \
    search search_label configfile echo test sleep halt reboot; then
  # El Torito(no-emul) 必须以 cdboot.img 打头，后接 core.img，BIOS 才能正确加载 GRUB
  cat /usr/lib/grub/i386-pc/cdboot.img "$BUILD/boot/grub/core.img" \
      > "$BUILD/boot/grub/eltorito.img"
  echo "BIOS 引导镜像 OK ($(stat -c%s "$BUILD/boot/grub/eltorito.img") bytes)"
else
  echo "ERROR: BIOS 引导镜像生成失败"; exit 1
fi
# UEFI (x86_64-efi)
if grub-mkimage -O x86_64-efi -o "$BUILD/EFI/BOOT/BOOTX64.EFI" \
    -p /EFI/BOOT iso9660 normal linux minicmd efi_gop efi_uga all_video video \
    gfxterm font gfxmenu png gzio part_gpt part_msdos search search_label \
    configfile echo test sleep halt reboot; then
  echo "UEFI 引导镜像 OK ($(stat -c%s "$BUILD/EFI/BOOT/BOOTX64.EFI") bytes)"
else
  echo "ERROR: UEFI 引导镜像生成失败"; exit 1
fi

echo "=== [7/9] 写入版本信息 ==="
echo "QIUOS $VERSION" > "$BUILD/live/VERSION"
echo "Kernel: $KVER" >> "$BUILD/live/VERSION"

echo "=== [8/9] 生成 ISO ==="
# UEFI 固件只能从 FAT 读 .efi：做一个 FAT16 小分区镜像，作为 El Torito EFI 引导项
EFI_IMG="$BUILD/boot/grub/efi.img"
rm -f "$EFI_IMG"
dd if=/dev/zero of="$EFI_IMG" bs=1M count=16 status=none
mkfs.vfat -F 16 -n QIUOSEFI "$EFI_IMG" > /dev/null
mmd -i "$EFI_IMG" ::/EFI ::/EFI/BOOT ::/EFI/BOOT/fonts
mcopy -i "$EFI_IMG" "$BUILD/EFI/BOOT/BOOTX64.EFI" ::/EFI/BOOT/BOOTX64.EFI
mcopy -i "$EFI_IMG" "$BUILD/EFI/BOOT/grub.cfg" ::/EFI/BOOT/grub.cfg
mcopy -i "$EFI_IMG" /usr/share/grub/unicode.pf2 ::/EFI/BOOT/fonts/unicode.pf2
echo "EFI 分区镜像: $(ls -lh "$EFI_IMG" | awk '{print $5}')"

xorriso -as mkisofs \
  -iso-level 3 -V "QIUOS_LIVE" -A "QIUOS" \
  -b boot/grub/eltorito.img -c boot/grub/boot.cat \
  -no-emul-boot -boot-load-size 4 -boot-info-table \
  -eltorito-alt-boot -e boot/grub/efi.img -no-emul-boot \
  -o "$ISO_OUT" "$BUILD" 2>&1 | tail -8

echo "=== [9/9] 完成 ==="
ls -lh "$ISO_OUT"

# 生成校验与在线更新元数据（供下载站与 qiu-update 使用）
SHA=$(sha256sum "$ISO_OUT" | awk '{print $1}')
SIZE=$(stat -c%s "$ISO_OUT")
echo "$SHA  $(basename "$ISO_OUT")" > "$ISO_OUT.sha256"
PUBDIR="$BASE/qiu-cloud/public"
if [ -d "$PUBDIR" ]; then
  cp -f "$ISO_OUT" "$PUBDIR/$(basename "$ISO_OUT")"
  echo "$SHA  $(basename "$ISO_OUT")" > "$PUBDIR/$(basename "$ISO_OUT").sha256"
  cat > "$PUBDIR/update.json" <<UPDEOF
{
  "version": "$VERSION",
  "isoUrl": "/$(basename "$ISO_OUT")",
  "sha256": "$SHA",
  "size": $SIZE,
  "releasedAt": "$(date -u +%Y-%m-%d)",
  "notes": "QIU++ 编程语言与原生 IDE · 系统监视器/图片查看器/星火应用商店 · 显卡/无线/蓝牙/外设驱动与完整固件 · OOBE 环境选择 · QIU Safe 安全中心 · 在线更新与磁盘重装",
  "minVersion": "0.1.0"
}
UPDEOF
  echo "已更新 $PUBDIR/update.json"
  # 下载页里的哈希/大小与镜像保持同步（避免每次重建后手改）
  DL="$PUBDIR/download.html"
  if [ -f "$DL" ]; then
    SIZE_H=$(printf "%'d" "$SIZE" 2>/dev/null || echo "$SIZE")
    python3 - "$DL" "$SHA" "$SIZE_H" <<'PYSYNC'
import re, sys
path, sha, size = sys.argv[1], sys.argv[2], sys.argv[3]
s = open(path, encoding="utf-8").read()
s = re.sub(r'(id="sha">)[0-9a-f]{64}', r'\g<1>' + sha, s)
s = re.sub(r'<span class="v dim">[^<]*字节）</span>',
           '<span class="v dim">1.1 GB（' + size + ' 字节）</span>', s, count=1)
open(path, "w", encoding="utf-8").write(s)
PYSYNC
    echo "已同步下载页哈希/大小"
  fi
fi
echo "SHA-256: $SHA"
echo "大小: $SIZE 字节"
echo "QIUOS ISO 已生成: $ISO_OUT"
