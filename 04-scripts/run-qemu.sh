#!/bin/bash
# 在本地启动 QIUOS ISO —— 鼠标精准 + 键盘兼容
# 用法：bash run-qemu.sh [ISO路径]
#   QIU_KB_LAYOUT=de bash run-qemu.sh           # 非美式键盘（de/fr/jp 等）
#   QIU_VNC=1 bash run-qemu.sh                  # 无头 + VNC（端口 5900）
#   QIU_PERSIST=1 bash run-qemu.sh              # 附带 4G ext4 持久化磁盘（QIUOS-PERSIST）
#   QIU_PERSIST_SIZE=8G QIU_PERSIST=1 bash run-qemu.sh
#   QIU_PERSIST_IMG=/path/persist.img QIU_PERSIST=1 bash run-qemu.sh

ISO="${1:-$(dirname "$0")/../QIUOS-0.2.0.iso}"
MEM="${QIU_MEM:-2048}"
KB="${QIU_KB_LAYOUT:-en-us}"
PERSIST="${QIU_PERSIST:-0}"
PERSIST_SIZE="${QIU_PERSIST_SIZE:-4G}"
PERSIST_IMG="${QIU_PERSIST_IMG:-$(dirname "$0")/../qiuos-persist.img}"

if [ ! -f "$ISO" ]; then
    echo "找不到镜像：$ISO" >&2
    exit 1
fi

ARGS=(
    -machine q35
    -m "$MEM" -smp 2
    -cdrom "$ISO" -boot d
    -vga std
    -usb
    -device usb-tablet          # 绝对定位：鼠标点哪是哪，无需 Ctrl+Alt 抓取
    -device usb-kbd             # USB 键盘：兼容多数笔记本/机械键盘
    -k "$KB"                    # 键盘布局映射，按你实际键盘改
    -rtc base=localtime
)

# 持久化磁盘：QIU_PERSIST=1 时挂载（不存在则创建并格式化为 ext4）
if [ "$PERSIST" = "1" ]; then
    if [ ! -f "$PERSIST_IMG" ]; then
        echo "创建持久化镜像: $PERSIST_IMG ($PERSIST_SIZE)"
        if command -v truncate >/dev/null 2>&1; then
            truncate -s "$PERSIST_SIZE" "$PERSIST_IMG"
        else
            dd if=/dev/zero of="$PERSIST_IMG" bs=1M count=4096 status=none
        fi
        mkfs.ext4 -F -L QIUOS-PERSIST "$PERSIST_IMG" >/dev/null
    fi
    ARGS+=(-drive "file=$PERSIST_IMG,if=virtio,format=raw")
    echo "持久化磁盘: $PERSIST_IMG"
fi

if [ "${QIU_VNC:-0}" = "1" ]; then
    ARGS+=(-display none -vnc :0)
    echo "VNC 地址: localhost:5900"
else
    ARGS+=(-display gtk)
fi

echo "启动: qemu-system-x86_64 ${ARGS[*]}"
exec qemu-system-x86_64 "${ARGS[@]}"
