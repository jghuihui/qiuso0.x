"""QIUOS 原生设置 · 壁纸 / 主题色 / 用户 / 系统信息（原生 GTK，写真实配置）。"""

import os
import sys
import json
import subprocess

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import theme as T

CONFIG = "/var/lib/qiuos/desktop.json"
WALLPAPERS = {
    "暗夜（默认）": "/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture/qiu-night.png",
    "流光 1": "/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture/Fluent-1.png",
    "流光 3": "/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture/Fluent-3.jpg",
    "流光 5": "/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture/Fluent-5.png",
}
ACCENTS = {
    "冷蓝": "#7FB6F5", "青绿": "#8FB8A8", "紫罗兰": "#C6A9E8",
    "暖橙": "#E0A98F", "雾灰": "#9DB4C0", "纯白": "#E8EEF7",
}


def persistence_label():
    """读取 initramfs 写入的持久化标记；无标记时按根文件系统推断。"""
    try:
        with open("/run/qiuos/persistence", "r", encoding="utf-8") as f:
            mode = f.read().strip()
    except Exception:
        mode = ""
    if mode == "disk":
        return "已启用 · 独立分区"
    if mode == "file":
        return "已启用 · 镜像文件"
    if mode == "tmpfs":
        return "临时模式（重启后丢失）"
    try:
        fstype = subprocess.run(["findmnt", "-n", "-o", "FSTYPE", "/"],
                                capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        fstype = ""
    if fstype and fstype != "overlay":
        return "已安装系统 · 磁盘持久化"
    return "未知"


def create_window(shell):
    win = Gtk.Window(title="设置 · QIUOS")
    win.set_default_size(620, 460)
    win.set_name("qiu-win")
    nb = Gtk.Notebook()
    win.add(nb)

    # 个性化
    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    page.set_border_width(20)
    lbl = Gtk.Label(label="壁纸")
    lbl.set_xalign(0)
    page.pack_start(lbl, False, False, 0)
    wall_store = Gtk.ListStore(str, str)
    for name, path in WALLPAPERS.items():
        wall_store.append([name, path])
    wall_combo = Gtk.ComboBox(model=wall_store)
    cell = Gtk.CellRendererText()
    wall_combo.pack_start(cell, True)
    wall_combo.add_attribute(cell, "text", 0)
    current_wall = shell.cfg.get("wallpaper", "")
    for i, row in enumerate(wall_store):
        if row[1] == current_wall:
            wall_combo.set_active(i)
    page.pack_start(wall_combo, False, False, 0)

    lbl2 = Gtk.Label(label="主题色")
    lbl2.set_xalign(0)
    page.pack_start(lbl2, False, False, 0)
    accent_store = Gtk.ListStore(str, str)
    for name, color in ACCENTS.items():
        accent_store.append([name, color])
    accent_combo = Gtk.ComboBox(model=accent_store)
    accent_combo.pack_start(cell, True)
    accent_combo.add_attribute(cell, "text", 0)
    page.pack_start(accent_combo, False, False, 0)

    apply_btn = Gtk.Button(label="应用并保存")
    apply_btn.set_name("qiu-btn")
    def on_apply(btn):
        wi = wall_combo.get_active()
        ai = accent_combo.get_active()
        if wi >= 0:
            shell.cfg["wallpaper"] = wall_store[wi][1]
        if ai >= 0:
            shell.cfg["accent"] = accent_store[ai][1]
        save(shell.cfg)
        shell.desktop.refresh_wallpaper()
    apply_btn.connect("clicked", on_apply)
    page.pack_start(apply_btn, False, False, 8)
    nb.append_page(page, Gtk.Label(label="个性化"))

    # 系统信息
    info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    info.set_border_width(20)
    try:
        uname = subprocess.run(["uname", "-a"], capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        uname = "Linux 6.12 LTS"
    kv = [
        ("系统", "QIUOS 0.2.0 · 原生 GTK 桌面"),
        ("内核", uname),
        ("桌面", "GTK3 + Openbox（无浏览器套壳）"),
        ("后端", "qiuosd · LIVE · QIU Safe"),
        ("持久化", persistence_label()),
        ("用户", shell.cfg.get("user", "qiu") + "@" + shell.cfg.get("hostname", "qiuos")),
        ("图形", "Xorg :0 · 暗夜极简"),
        ("编程语言", "QIU++ · qiuc（Linux C 后端 → ELF）"),
        ("应用商店", "已启用" if shell.cfg.get("store_enabled", False) else "未启用（OOBE 可选择）"),
    ]
    for k, v in kv:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        a = Gtk.Label(label=k); a.set_name("qiu-dim"); a.set_xalign(0); a.set_size_request(80, -1)
        b = Gtk.Label(label=v); b.set_xalign(0); b.set_line_wrap(True)
        row.pack_start(a, False, False, 0)
        row.pack_start(b, True, True, 0)
        info.pack_start(row, False, False, 0)
    nb.append_page(info, Gtk.Label(label="系统"))

    # 账户
    acct = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    acct.set_border_width(20)
    ulbl = Gtk.Label(label="当前用户")
    ulbl.set_name("qiu-menu-title"); ulbl.set_xalign(0)
    acct.pack_start(ulbl, False, False, 0)
    for k, v in [("用户名", shell.cfg.get("user", "qiu")), ("主机名", shell.cfg.get("hostname", "qiuos")),
                 ("家目录", "/home/" + shell.cfg.get("user", "qiu")), ("会话", "本地原生桌面")]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        a = Gtk.Label(label=k); a.set_name("qiu-dim"); a.set_size_request(80, -1); a.set_xalign(0)
        b = Gtk.Label(label=v); b.set_xalign(0)
        row.pack_start(a, False, False, 0)
        row.pack_start(b, False, False, 0)
        acct.pack_start(row, False, False, 0)
    nb.append_page(acct, Gtk.Label(label="账户"))

    return win


def save(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
