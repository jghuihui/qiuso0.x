"""QIUOS 关于页 · 原生 GTK。"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

def create_window(shell):
    win = Gtk.Window(title="关于 QIUOS")
    win.set_default_size(460, 340)
    win.set_name("qiu-win")
    v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    v.set_border_width(28)
    win.add(v)
    title = Gtk.Label(label="QIUOS 0.2.0")
    title.set_name("qiu-title")
    v.pack_start(title, False, False, 0)
    sub = Gtk.Label(label="原生 GTK3 桌面 · 暗夜极简")
    sub.set_name("qiu-muted")
    v.pack_start(sub, False, False, 0)
    sep = Gtk.Separator()
    v.pack_start(sep, False, False, 6)
    for line in [
        "QIU Technology · 全 SVG 图标 · 无渐变设计",
"语言：QIU++ · qiuc（Linux C 后端 → ELF）+ 原生 GTK3 IDE",
        "桌面：Python GTK3 + Openbox（不含 Chrome / HTML / WebView）",
        "内核：Linux 6.12 LTS · 引导：GRUB BIOS + UEFI",
        "后端：qiuosd · 真实命令执行 + QIU Safe 审计",
        "文件：qiuosd /api/fs/* 真实读写 /home",
    ]:
        l = Gtk.Label(label=line)
        l.set_xalign(0)
        l.set_line_wrap(True)
        v.pack_start(l, False, False, 2)
    btn = Gtk.Button(label="关闭")
    btn.set_name("qiu-btn")
    btn.connect("clicked", lambda b: win.destroy())
    v.pack_start(btn, False, False, 12)
    return win
