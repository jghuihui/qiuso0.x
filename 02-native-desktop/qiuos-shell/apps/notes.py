"""QIUOS 原生便签 · 真实保存到 /var/lib/qiuos/notes.json。"""

import os, sys, json
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

NOTES = "/var/lib/qiuos/notes.json"

def create_window(shell):
    win = Gtk.Window(title="便签 · QIUOS")
    win.set_default_size(500, 420)
    win.set_name("qiu-win")
    v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    win.add(v)
    view = Gtk.TextView()
    view.set_name("qiu-win")
    view.set_wrap_mode(Gtk.WrapMode.WORD)
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.add(view)
    v.pack_start(scroll, True, True, 0)
    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    bar.set_border_width(8)
    status = Gtk.Label(label=""); status.set_xalign(0); status.set_name("qiu-dim")
    save = Gtk.Button(label="保存"); save.set_name("qiu-btn")
    bar.pack_start(status, True, True, 0)
    bar.pack_end(save, False, False, 0)
    v.pack_start(bar, False, False, 0)
    buf = view.get_buffer()
    try:
        with open(NOTES, "r", encoding="utf-8") as f:
            buf.set_text(json.load(f).get("text", ""))
    except Exception:
        buf.set_text("")
    def on_save(btn):
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        try:
            os.makedirs(os.path.dirname(NOTES), exist_ok=True)
            with open(NOTES, "w", encoding="utf-8") as f:
                json.dump({"text": text}, f, ensure_ascii=False)
            status.set_text("已保存到 /var/lib/qiuos/notes.json")
        except Exception as e:
            status.set_text("保存失败：" + str(e))
    save.connect("clicked", on_save)
    return win
