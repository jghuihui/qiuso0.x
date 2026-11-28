"""QIUOS 原生文件管理器 · 对接 qiuosd /api/fs/* 真实文件读写。"""

import os
import sys
import json
import urllib.parse
import urllib.request
import urllib.error

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import theme as T

BACKEND = os.environ.get("QIUOS_BACKEND", "http://127.0.0.1:8890")


def api(path, payload=None):
    url = BACKEND + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"ok": False, "error": "HTTP " + str(e.code)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def create_window(shell):
    win = Gtk.Window(title="文件管理器 · QIUOS")
    win.set_default_size(860, 540)
    win.set_name("qiu-win")
    user = shell.cfg.get("user", "qiu")

    main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.add(main)

    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    header.set_name("qiu-header")
    header.set_border_width(8)
    back = Gtk.Button(label="← 返回")
    back.set_name("qiu-btn")
    up = Gtk.Button(label="↑ 上级")
    up.set_name("qiu-btn")
    path_label = Gtk.Label(label="/home/" + user)
    path_label.set_name("qiu-muted")
    header.pack_start(back, False, False, 0)
    header.pack_start(up, False, False, 0)
    header.pack_start(path_label, False, False, 4)
    main.pack_start(header, False, False, 0)

    toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    toolbar.set_border_width(6)
    # 按钮先创建并布局，事件在下方函数定义完成后再连接
    new_btn = Gtk.Button(label="新建文件夹")
    new_btn.set_name("qiu-btn")
    refresh_btn = Gtk.Button(label="刷新")
    refresh_btn.set_name("qiu-btn")
    toolbar.pack_start(new_btn, False, False, 0)
    toolbar.pack_start(refresh_btn, False, False, 0)
    main.pack_start(toolbar, False, False, 0)

    store = Gtk.ListStore(str, str, str)  # name, type, size
    tree = Gtk.TreeView(model=store)
    for col_i, title in enumerate(["名称", "类型", "大小"]):
        renderer = Gtk.CellRendererText()
        col = Gtk.TreeViewColumn(title, renderer, text=col_i)
        tree.append_column(col)
    sel = tree.get_selection()
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.add(tree)
    main.pack_start(scroll, True, True, 0)

    status = Gtk.Label(label="")
    status.set_name("qiu-dim")
    status.set_xalign(0)
    main.pack_start(status, False, False, 0)

    current = [""]

    def load(path=""):
        current[0] = path
        result = api(f"/api/fs/list?path={urllib.parse.quote(path)}&user={urllib.parse.quote(user)}")
        store.clear()
        if result.get("ok") or result.get("entries"):
            for e in result.get("entries", []):
                name = e.get("name", "?")
                etype = "文件夹" if e.get("type") in ("dir", "folder", "directory") else "文件"
                size = "" if etype == "文件夹" else str(e.get("size", ""))
                store.append([name, etype, size])
            path_label.set_text("/home/" + user + ("/" + path if path else ""))
            status.set_text(f"{len(store)} 个项目 · qiuosd 真实目录")
        else:
            status.set_text("读取失败：" + str(result.get("error", "?")))

    def refresh(btn=None):
        load(current[0])

    def on_activate(treeview, path, col):
        name = store[path][0]
        etype = store[path][1]
        if etype == "文件夹":
            load((current[0] + "/" + name).lstrip("/"))

    def on_new_folder(btn):
        dialog = Gtk.Dialog(title="新建文件夹", parent=win, flags=0,
                            buttons=(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
                                     Gtk.STOCK_OK, Gtk.ResponseType.OK))
        entry = Gtk.Entry()
        dialog.get_content_area().pack_start(entry, False, False, 6)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            name = entry.get_text().strip()
            if name:
                res = api("/api/fs/mkdir", {"path": (current[0] + "/" + name).lstrip("/"), "user": user})
                if res.get("ok"):
                    refresh()
                else:
                    status.set_text("创建失败：" + str(res.get("error", "?")))
        dialog.destroy()

    def on_back(btn):
        parts = [p for p in current[0].split("/") if p]
        load("/".join(parts[:-1]))

    def on_up(btn):
        parts = [p for p in current[0].split("/") if p]
        load("/".join(parts[:-1]))

    new_btn.connect("clicked", on_new_folder)
    refresh_btn.connect("clicked", refresh)
    tree.connect("row-activated", on_activate)
    back.connect("clicked", on_back)
    up.connect("clicked", on_up)
    load("")
    return win
