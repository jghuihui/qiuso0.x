"""星火应用商店 · 联网 apt 安装开发环境与常用软件，并提供离线 deb 缓存。"""

import json
import os
import subprocess
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

sys_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if sys_path not in __import__("sys").path:
    __import__("sys").path.insert(0, sys_path)
import theme as T

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "appstore.json")
OFFLINE_DEBS = "/opt/qiuos/store/debs"


def _load_apps():
    path = os.path.normpath(DATA)
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f).get("apps", [])
    except Exception:
        return [
            {"id": "python3", "name": "Python 3", "category": "开发环境",
             "package": "python3", "icon": "code", "desc": "Python 3 解释器"},
            {"id": "gcc", "name": "GCC 编译器", "category": "开发环境",
             "package": "build-essential", "icon": "code", "desc": "C/C++ 编译工具链"},
            {"id": "java", "name": "OpenJDK 17", "category": "开发环境",
             "package": "openjdk-17-jdk-headless", "icon": "code", "desc": "Java 17 开发环境"},
            {"id": "git", "name": "Git", "category": "开发环境",
             "package": "git", "icon": "code", "desc": "版本控制工具"},
        ]


def _installed(pkg):
    try:
        r = subprocess.run(["dpkg-query", "-W", "-f=${Status}", pkg],
                           capture_output=True, text=True, timeout=8)
        return r.returncode == 0 and "install ok installed" in r.stdout
    except Exception:
        return False


def create_window(shell):
    win = Gtk.Window(title="星火应用商店 · QIUOS")
    win.set_default_size(820, 600)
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
    title = Gtk.Label(label="星火应用商店 · 开发环境在线下载")
    title.set_name("qiu-title")
    title.set_xalign(0)
    header.pack_start(title, False, False, 0)
    header.pack_start(Gtk.Label(label=""), True, True, 0)
    status = Gtk.Label(label="就绪")
    status.set_name("qiu-muted")
    header.pack_end(status, False, False, 0)
    root.pack_start(header, False, False, 0)

    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    root.pack_start(paned, True, True, 0)

    cat_store = Gtk.ListStore(str)
    cat_tree = Gtk.TreeView(model=cat_store)
    cat_tree.append_column(Gtk.TreeViewColumn("分类", Gtk.CellRendererText(), text=0))
    cat_scroll = Gtk.ScrolledWindow()
    cat_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    cat_scroll.add(cat_tree)
    cat_scroll.set_size_request(150, -1)
    paned.pack1(cat_scroll, False, False)

    app_store = Gtk.ListStore(str, str, str, str, str, bool)  # name, pkg, icon, desc, state, installed
    app_tree = Gtk.TreeView(model=app_store)
    for i, (label, width) in enumerate([("应用", 150), ("说明", 300), ("状态", 90)]):
        col = Gtk.TreeViewColumn(label, Gtk.CellRendererText(), text=i)
        col.set_min_width(width)
        app_tree.append_column(col)
    app_scroll = Gtk.ScrolledWindow()
    app_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    app_scroll.add(app_tree)
    paned.pack2(app_scroll, True, False)

    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    bar.set_border_width(8)
    hint = Gtk.Label(label="提示：开发环境通过 apt 联网下载；离线 deb 缓存位于 /opt/qiuos/store/debs")
    hint.set_name("qiu-dim")
    hint.set_xalign(0)
    bar.pack_start(hint, True, True, 0)
    install_btn = Gtk.Button(label="安装 / 更新")
    install_btn.set_name("qiu-btn")
    bar.pack_end(install_btn, False, False, 0)
    root.pack_start(bar, False, False, 0)

    apps = _load_apps()
    current_cat = {"name": "全部"}
    selected = {"pkg": ""}

    def refresh_categories():
        cat_store.clear()
        cat_store.append(["全部"])
        cats = []
        for a in apps:
            c = a.get("category", "其他")
            if c not in cats:
                cats.append(c)
        for c in cats:
            cat_store.append([c])
        cat_tree.get_selection().select_path(Gtk.TreePath.new_first())

    def refresh_apps():
        app_store.clear()
        for a in apps:
            if current_cat["name"] != "全部" and a.get("category") != current_cat["name"]:
                continue
            pkg = a.get("package", "")
            ok = _installed(pkg)
            app_store.append([a.get("name", pkg), pkg, a.get("icon", "appshop"),
                              a.get("desc", ""), "已安装" if ok else "未安装", ok])

    def on_cat_changed(selection):
        model, it = selection.get_selected()
        if it:
            current_cat["name"] = model.get(it, 0)
            refresh_apps()

    def on_app_selected(selection):
        model, it = selection.get_selected()
        if it:
            selected["pkg"] = model.get(it, 1)

    cat_tree.get_selection().connect("changed", on_cat_changed)
    app_tree.get_selection().connect("changed", on_app_selected)

    def on_install(btn):
        pkg = selected["pkg"]
        if not pkg:
            shell.show_error("请先选择一个应用")
            return
        status.set_text("正在安装 " + pkg + " …")
        install_btn.set_sensitive(False)

        def work():
            try:
                env = dict(os.environ)
                env["DEBIAN_FRONTEND"] = "noninteractive"
                p = subprocess.run(["apt-get", "install", "-y", pkg],
                                   capture_output=True, text=True, timeout=600, env=env)
                out = (p.stdout + p.stderr).strip()
            except Exception as exc:
                p = type("P", (), {"returncode": -1})()
                out = str(exc)

            def done():
                install_btn.set_sensitive(True)
                status.set_text("安装完成" if p.returncode == 0 else "安装失败")
                if out:
                    dlg = Gtk.MessageDialog(
                        transient_for=win, flags=0,
                        message_type=Gtk.MessageType.INFO,
                        buttons=Gtk.ButtonsType.OK,
                        text=(out[-3000:]))
                    dlg.set_name("qiu-menu")
                    dlg.run()
                    dlg.destroy()
                refresh_apps()
                return False
            GLib.idle_add(done)

        threading.Thread(target=work, daemon=True).start()

    install_btn.connect("clicked", on_install)
    refresh_categories()
    refresh_apps()
    return win
