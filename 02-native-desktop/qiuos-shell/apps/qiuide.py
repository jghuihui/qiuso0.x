"""QIU++ 原生 IDE · 使用 /opt/qiuos/qiu/bin/qiuc 编译运行 QIU++ 程序。"""

import os
import subprocess

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango

sys_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if sys_path not in __import__("sys").path:
    __import__("sys").path.insert(0, sys_path)
import theme as T

QIUC = "/opt/qiuos/qiu/bin/qiuc"
EXAMPLES = "/opt/qiuos/qiu/examples"


def _notify(shell, message):
    fn = getattr(shell, "toast", None) or getattr(shell, "show_error", None)
    if fn:
        fn(message)


def _run_editor(shell, path):
    try:
        out = subprocess.run(
            ["/usr/bin/xdg-open", path], capture_output=True, text=True, timeout=5)
        if out.returncode != 0:
            _notify(shell, "无法打开编辑器：" + (out.stderr.strip() or "未知错误"))
    except Exception as exc:
        _notify(shell, "无法打开编辑器：" + str(exc))


def create_window(shell):
    win = Gtk.Window(title="QIU++ IDE · QIUOS")
    win.set_default_size(880, 640)
    win.set_name("qiu-win")

    provider = Gtk.CssProvider()
    try:
        provider.load_from_data((T.GLOBAL_CSS + """
        #qiuide-status{font-family: 'Noto Sans Mono CJK SC', monospace; font-size: 12px;}
        """).encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:
        pass

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.add(root)

    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    header.set_name("qiu-header")
    header.set_border_width(8)
    title = Gtk.Label(label="QIU++ IDE · C 后端 → ELF")
    title.set_name("qiu-title")
    title.set_xalign(0)
    header.pack_start(title, False, False, 0)
    header.pack_start(Gtk.Label(label=""), True, True, 0)
    for label, tip, cb in [
        ("新建", "新建 QIU++ 源文件", lambda b: on_new(b)),
        ("打开", "打开 QIU++ 源文件", lambda b: on_open(b)),
        ("运行", "qiuc run", lambda b: on_action(b, "run")),
        ("编译", "qiuc build", lambda b: on_action(b, "build")),
    ]:
        btn = Gtk.Button(label=label)
        btn.set_name("qiu-btn")
        btn.set_tooltip_text(tip)
        btn.connect("clicked", cb)
        header.pack_start(btn, False, False, 0)
    root.pack_start(header, False, False, 0)

    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    root.pack_start(paned, True, True, 0)

    # 左侧示例/文件列表
    left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    left.set_size_request(210, -1)
    left_lbl = Gtk.Label(label="示例与源文件")
    left_lbl.set_name("qiu-dim")
    left_lbl.set_xalign(0)
    left.pack_start(left_lbl, False, False, 6)
    store = Gtk.ListStore(str, str)
    tree = Gtk.TreeView(model=store)
    renderer = Gtk.CellRendererText()
    col = Gtk.TreeViewColumn("", renderer, text=0)
    tree.append_column(col)
    sel = tree.get_selection()
    tree_scroll = Gtk.ScrolledWindow()
    tree_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    tree_scroll.add(tree)
    left.pack_start(tree_scroll, True, True, 0)
    paned.pack1(left, False, False)

    # 右侧编辑与输出
    right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    source_view = Gtk.TextView()
    source_view.set_name("qiu-win")
    source_view.set_wrap_mode(Gtk.WrapMode.NONE)
    source_view.modify_font(Pango.FontDescription("Noto Sans Mono CJK SC 12"))
    source_scroll = Gtk.ScrolledWindow()
    source_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    source_scroll.add(source_view)
    right.pack_start(source_scroll, True, True, 0)

    out_view = Gtk.TextView()
    out_view.set_name("qiu-win")
    out_view.set_editable(False)
    out_view.modify_font(Pango.FontDescription("Noto Sans Mono CJK SC 11"))
    out_scroll = Gtk.ScrolledWindow()
    out_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    out_scroll.add(out_view)
    out_scroll.set_size_request(-1, 170)
    right.pack_start(out_scroll, False, False, 0)

    status = Gtk.Label(label="就绪")
    status.set_name("qiuide-status")
    status.set_xalign(0)
    right.pack_start(status, False, False, 4)
    paned.pack2(right, True, False)

    current = {"path": ""}
    source_buf = source_view.get_buffer()
    out_buf = out_view.get_buffer()

    def set_text(buf, text):
        buf.set_text(text or "")

    def append_out(text):
        out_buf.insert(out_buf.get_end_iter(), text or "")
        out_scroll.get_vadjustment().set_value(
            out_scroll.get_vadjustment().get_upper())

    def refresh_examples():
        store.clear()
        if os.path.isdir(EXAMPLES):
            for name in sorted(os.listdir(EXAMPLES)):
                if name.endswith(".qiu"):
                    store.append([name, os.path.join(EXAMPLES, name)])
        if current["path"]:
            store.append(["[当前] " + os.path.basename(current["path"]), current["path"]])

    def load_path(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                set_text(source_buf, f.read())
            current["path"] = path
            status.set_text(path)
        except Exception as exc:
            _notify(shell, "读取失败：" + str(exc))

    def on_tree_selected(tree_sel):
        model, it = tree_sel.get_selected()
        if it:
            load_path(model.get(it, 1))

    sel.connect("changed", on_tree_selected)

    def on_new(btn):
        dlg = Gtk.FileChooserDialog(
            title="新建 QIU++ 文件", parent=win,
            action=Gtk.FileChooserAction.SAVE,
            buttons=("_取消", Gtk.ResponseType.CANCEL,
                     "_保存", Gtk.ResponseType.ACCEPT))
        dlg.set_current_name("hello.qiu")
        if dlg.run() == Gtk.ResponseType.ACCEPT:
            path = dlg.get_filename()
            if path and not path.endswith(".qiu"):
                path += ".qiu"
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write('// QIU++ 新程序\nprint("Hello QIU++!");\n')
                load_path(path)
                refresh_examples()
            except Exception as exc:
                _notify(shell, "创建失败：" + str(exc))
        dlg.destroy()

    def on_open(btn):
        dlg = Gtk.FileChooserDialog(
            title="打开 QIU++ 文件", parent=win,
            action=Gtk.FileChooserAction.OPEN,
            buttons=("_取消", Gtk.ResponseType.CANCEL,
                     "_打开", Gtk.ResponseType.ACCEPT))
        flt = Gtk.FileFilter()
        flt.set_name("QIU++ 源文件")
        flt.add_pattern("*.qiu")
        dlg.add_filter(flt)
        if dlg.run() == Gtk.ResponseType.ACCEPT:
            load_path(dlg.get_filename())
        dlg.destroy()

    def on_action(btn, action):
        path = current["path"]
        if not path:
            _notify(shell, "请先新建或打开源文件")
            return
        text = source_buf.get_text(source_buf.get_start_iter(),
                                   source_buf.get_end_iter(), True)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception as exc:
            _notify(shell, "保存失败：" + str(exc))
            return
        if not os.path.exists(QIUC):
            _notify(shell, "找不到 qiuc：" + QIUC)
            return
        set_text(out_buf, "")
        status.set_text("正在 " + action + "：" + os.path.basename(path))
        while Gtk.events_pending():
            Gtk.main_iteration()

        def work():
            cmd = [QIUC, action, path]
            cwd = os.path.dirname(path) or EXAMPLES
            try:
                p = subprocess.run(cmd, cwd=cwd, capture_output=True,
                                   text=True, timeout=60)
                GLib.idle_add(finish, p.returncode, p.stdout, p.stderr)
            except Exception as exc:
                GLib.idle_add(finish, -1, "", str(exc))

        def finish(code, stdout, stderr):
            append_out(stdout)
            append_out(stderr)
            if code == 0:
                status.set_text("完成：" + action)
            else:
                status.set_text("失败（退出码 " + str(code) + "）")
            return False

        import threading
        threading.Thread(target=work, daemon=True).start()

    refresh_examples()
    if current["path"] == "" and os.path.isdir(EXAMPLES):
        names = sorted(n for n in os.listdir(EXAMPLES) if n.endswith(".qiu"))
        if names:
            load_path(os.path.join(EXAMPLES, names[0]))
    return win
