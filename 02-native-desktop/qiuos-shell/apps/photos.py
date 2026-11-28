"""QIUOS 图片查看器 · 原生 GTK3 + GdkPixbuf，支持常见图片格式。"""

import os
import glob

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf

sys_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if sys_path not in __import__("sys").path:
    __import__("sys").path.insert(0, sys_path)
import theme as T

PATTERNS = ["*.png", "*.jpg", "*.jpeg", "*.gif", "*.bmp", "*.webp", "*.tif", "*.tiff", "*.svg"]


def create_window(shell):
    win = Gtk.Window(title="图片查看器 · QIUOS")
    win.set_default_size(840, 620)
    win.set_name("qiu-win")

    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(T.GLOBAL_CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:
        pass

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.add(root)

    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    header.set_name("qiu-header")
    header.set_border_width(8)
    for label, cb in [("打开", lambda b: on_open(b)),
                      ("上一张", lambda b: on_step(b, -1)),
                      ("下一张", lambda b: on_step(b, 1)),
                      ("适应窗口", lambda b: on_fit(b)),
                      ("原始大小", lambda b: on_original(b))]:
        btn = Gtk.Button(label=label)
        btn.set_name("qiu-btn")
        btn.connect("clicked", cb)
        header.pack_start(btn, False, False, 0)
    header.pack_start(Gtk.Label(label=""), True, True, 0)
    status = Gtk.Label(label="未打开图片")
    status.set_name("qiu-muted")
    header.pack_end(status, False, False, 0)
    root.pack_start(header, False, False, 0)

    scroller = Gtk.ScrolledWindow()
    scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    image = Gtk.Image()
    image.set_name("qiu-win")
    scroller.add(image)
    root.pack_start(scroller, True, True, 0)

    state = {"files": [], "index": -1, "fit": True}

    def show_current():
        if not state["files"] or state["index"] < 0:
            return
        path = state["files"][state["index"]]
        try:
            if state["fit"]:
                w = max(320, scroller.get_allocated_width() - 16)
                h = max(240, scroller.get_allocated_height() - 16)
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, w, h, True)
            else:
                pix = GdkPixbuf.Pixbuf.new_from_file(path)
            image.set_from_pixbuf(pix)
            status.set_text("%d / %d · %s" %
                            (state["index"] + 1, len(state["files"]),
                             os.path.basename(path)))
        except Exception as exc:
            status.set_text("无法打开：" + str(exc))

    def on_open(btn):
        dlg = Gtk.FileChooserDialog(
            title="打开图片", parent=win, action=Gtk.FileChooserAction.OPEN,
            buttons=("_取消", Gtk.ResponseType.CANCEL,
                     "_打开", Gtk.ResponseType.ACCEPT))
        flt = Gtk.FileFilter()
        flt.set_name("图片")
        for p in PATTERNS:
            flt.add_pattern(p)
        dlg.add_filter(flt)
        allflt = Gtk.FileFilter()
        allflt.set_name("所有文件")
        allflt.add_pattern("*")
        dlg.add_filter(allflt)
        if dlg.run() == Gtk.ResponseType.ACCEPT:
            path = dlg.get_filename()
            d = os.path.dirname(path)
            files = []
            for pat in PATTERNS:
                files.extend(glob.glob(os.path.join(d, pat)))
            files = sorted(set(files))
            state["files"] = files
            state["index"] = files.index(path) if path in files else 0
            show_current()
        dlg.destroy()

    def on_step(btn, delta):
        if not state["files"]:
            return
        state["index"] = (state["index"] + delta) % len(state["files"])
        show_current()

    def on_fit(btn):
        state["fit"] = True
        show_current()

    def on_original(btn):
        state["fit"] = False
        show_current()

    def on_resize(widget, alloc):
        if state["fit"]:
            show_current()

    scroller.connect("size-allocate", on_resize)
    return win
