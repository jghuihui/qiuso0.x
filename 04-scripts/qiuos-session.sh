#!/bin/bash
# QIUOS 0.2.0 原生桌面会话：Xorg + Openbox + qiuosd + 蓝牙 + 原生 GTK3 Shell
# 首次启动先跑 OOBE 向导；不含 Chrome / HTML / WebView。
# 安装位置：/usr/local/bin/qiuos-session.sh
# 日志目录：/var/log/qiuos/

export DISPLAY=:0
export XDG_RUNTIME_DIR=/run/user/0
export HOME=/root
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export GI_TYPELIB_PATH=/usr/lib/x86_64-linux-gnu/girepository-1.0
export GDK_BACKEND=x11

LOG=/var/log/qiuos
mkdir -p "$LOG" "$XDG_RUNTIME_DIR" /var/lib/qiuos
chmod 700 "$XDG_RUNTIME_DIR" 2>/dev/null

say() { echo "[qiuos-session] $*" >> "$LOG/session.log"; }
say "=== QIUOS 0.2.0 native session start $(date) ==="

{
    echo ""
    echo "  QIUOS 0.2.0 · 正在启动原生桌面（GTK3）..."
    echo "  若无响应：Ctrl+Alt+F1 查看日志，Ctrl+Alt+F2 进入控制台。"
} > /dev/tty1 2>/dev/null

rm -f /tmp/.X0-lock /tmp/.X11-unix/X0 2>/dev/null

# ---------- 1. Xorg ----------
say "starting Xorg on vt7"
/usr/bin/Xorg :0 vt7 -nolisten tcp -noreset \
    -logfile "$LOG/xorg.log" > "$LOG/xorg-stdout.log" 2>&1 &
XPID=$!

XOK=0
for i in $(seq 1 60); do
    if [ -S /tmp/.X11-unix/X0 ]; then XOK=1; break; fi
    if ! kill -0 "$XPID" 2>/dev/null; then break; fi
    sleep 0.5
done

if [ "$XOK" != "1" ]; then
    say "Xorg failed to start"
    {
        echo ""
        echo "  QIUOS: 图形界面启动失败（Xorg 未就绪）。"
        echo "  -------------------- xorg.log 末尾 --------------------"
        tail -n 25 "$LOG/xorg.log" 2>/dev/null
        echo "  -------------------------------------------------------"
    } > /dev/tty1 2>/dev/null
    exit 1
fi
say "Xorg ready"
# 切到 X 所在的 vt7（否则焦点留在 tty1，看起来像黑屏）
chvt 7 2>/dev/null || true

# ---------- 2. 窗口管理器 ----------
openbox > "$LOG/openbox.log" 2>&1 &
sleep 1
say "openbox started"

# 键盘布局：默认 us(pc105)；可用 QIU_XKB_LAYOUT / QIU_XKB_MODEL 覆盖以适配不同键盘。
# 同时关掉可能吞掉物理键盘输入的xim输入法触发键。
XKB_LAYOUT="${QIU_XKB_LAYOUT:-us}"
XKB_MODEL="${QIU_XKB_MODEL:-pc105}"
if command -v setxkbmap >/dev/null 2>&1; then
    setxkbmap -layout "$XKB_LAYOUT" -model "$XKB_MODEL" >> "$LOG/session.log" 2>&1 || true
    say "xkb layout=$XKB_LAYOUT model=$XKB_MODEL"
fi

# 合成器：让 Dock/菜单的圆角与半透明生效（无合成器时 alpha 会被渲染成黑块）
if command -v xcompmgr >/dev/null 2>&1; then
    # 只做合成 + 淡入淡出，不加窗口阴影：否则 Dock 圆角外会被投出矩形暗边
    xcompmgr -f > "$LOG/xcompmgr.log" 2>&1 &
    sleep 0.6
    say "compositor xcompmgr started"
fi

# ---------- 3. 真实后端 qiuosd（终端 / 文件 / 驱动 / 更新 / 无线） ----------
cd /opt/qiuos/backend 2>/dev/null && QIUOS_BACKEND_LIVE=1 python3 -m uvicorn server:app \
    --host 127.0.0.1 --port 8890 > "$LOG/qiuosd.log" 2>&1 &
say "service qiuosd started (LIVE, QIU Safe ON)"

# ---------- 3b. 有线网络自动取地址（不依赖 NetworkManager） ----------
for nic in /sys/class/net/*; do
    name=$(basename "$nic")
    [ "$name" = "lo" ] && continue
    [ -e "$nic/device" ] || continue
    [ -e "$nic/wireless" ] && continue
    [ -e "$nic/phy80211" ] && continue
    ip link set "$name" up 2>/dev/null || true
    if command -v busybox >/dev/null 2>&1; then
        busybox udhcpc -b -i "$name" -s /usr/share/udhcpc/default.script \
            -p "/run/udhcpc-$name.pid" >> "$LOG/dhcp-$name.log" 2>&1 &
        say "dhcp client started on $name"
    fi
done

# ---------- 4. 蓝牙 ----------
if systemctl start bluetooth 2>/dev/null; then
    say "bluetooth.service started"
elif [ -x /usr/libexec/bluetooth/bluetoothd ]; then
    /usr/libexec/bluetooth/bluetoothd -n > "$LOG/bluetoothd.log" 2>&1 &
    say "bluetoothd started manually"
else
    say "bluetoothd not present"
fi

# ---------- 5. 首次启动向导 / Live 安装模式 ----------
LIVE_MODE=0
if [ ! -f /var/lib/qiuos/installed ]; then
    LIVE_MODE=1
fi
if [ "$LIVE_MODE" = "0" ] && [ ! -f /var/lib/qiuos/oobe-done ]; then
    say "first boot: running OOBE"
    cd /opt/qiuos/shell
    python3 oobe.py >> "$LOG/oobe.log" 2>&1
    say "OOBE finished (exit=$?)"
else
    say "skip OOBE (live mode=$LIVE_MODE)"
fi

# ---------- 6. 原生 GTK 桌面 Shell ----------
say "launching native GTK shell"
cd /opt/qiuos/shell
python3 shell.py > "$LOG/qiuos-shell.log" 2>&1 &
SHELL_PID=$!
sleep 3
if ! kill -0 "$SHELL_PID" 2>/dev/null; then
    say "native shell exited unexpectedly"
    {
        echo ""
        echo "  QIUOS: 原生桌面启动失败。"
        echo "  ------------ qiuos-shell.log 末尾 ------------"
        tail -n 30 "$LOG/qiuos-shell.log" 2>/dev/null
        echo "  ---------------------------------------------"
    } > /dev/tty1 2>/dev/null
else
    say "native shell running pid=$SHELL_PID"
    echo "" > /dev/tty1
    echo "  QIUOS 0.2.0 原生桌面已就绪 · GTK3 + Openbox · 驱动/更新/QIU Safe 已就绪" > /dev/tty1
fi

# ---------- 7. Live 模式自动启动安装程序（像 Windows 安装介质） ----------
if [ "$LIVE_MODE" = "1" ]; then
    say "live mode: launching installer"
    cd /opt/qiuos/shell
    python3 apps/installer.py >> "$LOG/installer.log" 2>&1 &
    say "installer started (可关闭窗口后试用桌面)"
fi

wait "$SHELL_PID" 2>/dev/null
say "shell exited, keeping X session"
sleep infinity
