"""QIUOS 原生桌面 Shell · 暗夜极简 GTK3 实现

不使用 Chrome / HTML / WebView。所有界面元素是原生 GTK 控件，
图标为 SVG（经 GdkPixbuf 渲染）。布局：
  - 桌面层：Gtk.Window(above=False)，铺满，显示壁纸 + 图标
  - Dock：Gtk.Window(above=True)，底部居中，磨砂纯色
  - 开始菜单：Gtk.Window(popup)，从 Dock 升起
"""

import os
import sys
import json
import math
import subprocess
import datetime

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib, Pango

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import theme as T

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG = "/var/lib/qiuos/desktop.json"
WALLPAPERS = [
    "/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture/qiu-night.png",
    "/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture/Fluent-1.png",
    "/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture/Fluent-3.jpg",
    "/opt/qiuos/desktop/FluentOS-On-Web/Theme/Picture/Fluent-5.png",
]

# 应用注册表：id -> (名称, 图标, 模块脚本)
APPS = {
    "files": ("文件管理器", "files", "apps/file_manager.py"),
    "installer": ("安装 QIUOS", "install", "apps/installer.py"),
    "terminal": ("终端", "terminal", "apps/terminal.py"),
    "notes": ("便签", "notes", "apps/notes.py"),
    "drivers": ("驱动与硬件", "chip", "apps/drivers.py"),
    "update": ("系统更新", "refresh", "apps/update.py"),
    "safe": ("QIU Safe", "shield", "apps/safe.py"),
    "settings": ("设置", "settings", "apps/settings.py"),
    "calculator": ("计算器", "calculator", "apps/calculator.py"),
    "about": ("关于 QIUOS", "info", "apps/about.py"),
    "qiuide": ("QIU++ IDE", "code", "apps/qiuide.py"),
    "monitor": ("系统监视器", "monitor", "apps/monitor.py"),
    "photos": ("图片查看器", "photos", "apps/photos.py"),
    "appstore": ("星火应用商店", "appshop", "apps/appstore.py"),
}

DOCK_APPS = ["start", "files", "terminal", "qiuide", "monitor", "photos", "drivers", "update", "safe", "notes", "settings"]


def is_live():
    """Live 介质上没有 /var/lib/qiuos/installed；安装到磁盘后由安装器写入。"""
    return not os.path.exists("/var/lib/qiuos/installed")


def load_config():
    defaults = {
        "user": "qiu",
        "hostname": "qiuos",
        "wallpaper": WALLPAPERS[0],
        "accent": T.BLUE,
        "pinned": DOCK_APPS,
        "store_enabled": False,
    }
    try:
        with open(CONFIG, "r", encoding="utf-8") as f:
            defaults.update(json.load(f))
    except Exception:
        pass
    return defaults


def save_config(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def css():
    return """
    @define-color qiu_bg #05070B;
    @define-color qiu_panel #0B0F16;
    @define-color qiu_fg #E8EEF7;
    @define-color qiu_fg2 #98A4B6;
    @define-color qiu_fg3 #67717F;
    @define-color qiu_blue #7FB6F5;
    @define-color qiu_line rgba(255,255,255,0.075);

    #qiu-desktop { background-color: @qiu_bg; }
    #qiu-dock { background-color: rgba(11,15,22,0.92); border: 1px solid @qiu_line; border-radius: 14px; }
    #qiu-dock-button { background: transparent; border: none; padding: 6px; border-radius: 10px; }
    #qiu-dock-button:hover { background-color: rgba(255,255,255,0.06); }
    #qiu-dock-active { background-color: rgba(127,182,245,0.12); }
    #qiu-menu { background-color: #0B0F16; border: 1px solid @qiu_line; border-radius: 14px; }
    #qiu-menu-title { color: @qiu_fg3; font-size: 11px; letter-spacing: 1px; }
    #qiu-app-name { color: @qiu_fg; font-size: 12px; }
    #qiu-win { background-color: #0D1219; }
    #qiu-header { background-color: #0D1118; border-bottom: 1px solid @qiu_line; }
    #qiu-title { color: @qiu_fg; font-weight: 600; }
    #qiu-muted { color: @qiu_fg2; }
    #qiu-dim { color: @qiu_fg3; }
    #qiu-btn { background: transparent; border: 1px solid @qiu_line; border-radius: 8px; color: @qiu_fg; padding: 4px 10px; }
    #qiu-btn:hover { background: rgba(255,255,255,0.05); }
    #qiu-entry { background: #080B11; border: 1px solid rgba(255,255,255,0.12); border-radius: 8px; color: @qiu_fg; }
    #qiu-icon-label { color: #E8EEF7; font-size: 11px; text-shadow: 0 1px 3px #000; }
    """


class DesktopWindow(Gtk.Window):
    """桌面背景 + 图标层（always-below）"""

    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell = shell
        self.set_decorated(False)
        self.set_keep_below(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.stick()
        self.set_app_paintable(True)
        self.override_background_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.02, 0.027, 0.043, 1))
        self.bg = Gtk.Image()
        self.bg.set_name("qiu-desktop")
        self.bg.set_hexpand(True)
        self.bg.set_vexpand(True)
        self.bg.set_halign(Gtk.Align.FILL)
        self.bg.set_valign(Gtk.Align.FILL)
        self.icon_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.icon_box.set_halign(Gtk.Align.START)
        self.icon_box.set_valign(Gtk.Align.START)
        self.icon_box.set_margin_start(18)
        self.icon_box.set_margin_top(18)
        overlay = Gtk.Overlay()
        overlay.add(self.bg)
        overlay.add_overlay(self.icon_box)
        self.add(overlay)
        self.connect("button-press-event", self.on_button_press)
        self.connect("size-allocate", self.on_size)
        self._layout_icons()
        self._load_wallpaper()
        screen = Gdk.Screen.get_default()
        self.resize(screen.get_width(), screen.get_height())
        self.move(0, 0)

    def _load_wallpaper(self):
        """用 Pixbuf（无 pycairo 依赖）铺满壁纸并压暗。"""
        alloc = self.get_allocation()
        key = (alloc.width, alloc.height)
        if getattr(self, "_wall_key", None) == key:
            return
        self._wall_key = key
        w = max(alloc.width, 1280)
        h = max(alloc.height, 800)
        path = self.shell.cfg.get("wallpaper", "")
        if not os.path.exists(path):
            self.bg.set_from_pixbuf(None)
            return
        try:
            pix = GdkPixbuf.Pixbuf.new_from_file(path)
            scale = max(w / pix.get_width(), h / pix.get_height())
            nw, nh = int(pix.get_width() * scale), int(pix.get_height() * scale)
            pix = pix.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
            # qiu-night 本身为暗色；用 pixbuf 直接显示（无 pycairo 依赖）
            self.bg.set_from_pixbuf(pix)
        except Exception as e:
            print("wallpaper error:", e)

    def refresh_wallpaper(self):
        self._load_wallpaper()

    def on_size(self, widget, alloc):
        self._layout_icons()
        self._load_wallpaper()

    def _layout_icons(self):
        if getattr(self, "_icons_built", False):
            return
        self._icons_built = True
        appids = ["files", "terminal", "qiuide", "monitor", "photos", "notes", "settings", "calculator", "about"]
        if self.shell.cfg.get("store_enabled", False):
            appids.append("appstore")
        if is_live():
            appids.insert(0, "installer")
        for appid in appids:
            name, icon, _ = APPS[appid]
            item = Gtk.EventBox()
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            img = Gtk.Image.new_from_pixbuf(T.icon_pixbuf(icon, T.FG, 42))
            lbl = Gtk.Label(label=name)
            lbl.set_name("qiu-icon-label")
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_max_width_chars(11)
            box.pack_start(img, False, False, 0)
            box.pack_start(lbl, False, False, 0)
            item.add(box)
            item.connect("button-press-event", self.on_icon_press, appid)
            self.icon_box.pack_start(item, False, False, 0)

    def on_icon_press(self, widget, event, appid):
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 1:
            self.shell.launch(appid)

    def on_button_press(self, widget, event):
        self.shell.close_menu()


class DockButton(Gtk.EventBox):
    def __init__(self, shell, appid, label, icon, active=False):
        super().__init__()
        self.shell = shell
        self.appid = appid
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pix = T.icon_pixbuf(icon, T.FG, 26)
        self.img = Gtk.Image.new_from_pixbuf(pix)
        self.dot = Gtk.Label(label="")
        self.dot.set_size_request(4, 4)
        self.box.pack_start(self.img, False, False, 0)
        self.box.pack_start(self.dot, False, False, 0)
        self.add(self.box)
        self.set_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("button-press-event", self.on_press)
        self.connect("enter-notify-event", self.on_enter)
        self.connect("leave-notify-event", self.on_leave)
        self._active = active
        self.set_name("qiu-dock-active" if active else "qiu-dock-button")

    def set_active(self, active):
        self._active = active
        self.set_name("qiu-dock-active" if active else "qiu-dock-button")
        self.dot.set_label("●" if active else "")
        self.dot.modify_fg(Gtk.StateFlags.NORMAL, Gdk.Color.parse(T.BLUE)[1] if active else Gdk.Color.parse(T.PANEL)[1])
        try:
            self.dot.set_markup(f'<span foreground="{T.BLUE if active else "transparent"}">●</span>')
        except Exception:
            pass

    def on_enter(self, *a):
        self.set_state_flags(Gtk.StateFlags.PRELIGHT, False)

    def on_leave(self, *a):
        self.unset_state_flags(Gtk.StateFlags.PRELIGHT)

    def on_press(self, widget, event):
        if event.button != 1:
            return
        if self.appid == "start":
            self.shell.toggle_menu()
        else:
            self.shell.launch(self.appid)


class DockWindow(Gtk.Window):
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell = shell
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.stick()
        self.set_app_paintable(True)
        try:
            vis = self.get_screen().get_rgba_visual()
            if vis:
                self.set_visual(vis)
        except Exception:
            pass
        self.override_background_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0, 0, 0, 0))
        frame = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        frame.set_name("qiu-dock")
        frame.set_border_width(8)
        # 直接挂 Box：EventBox 自带 X 窗口背景，会在圆角外留下黑边
        self.add(frame)
        self.buttons = {}
        pinned = list(self.shell.cfg.get("pinned", DOCK_APPS))
        if is_live() and "installer" not in pinned:
            pinned.insert(1, "installer")
        elif not is_live() and "installer" in pinned:
            pinned.remove("installer")
        for appid in pinned:
            if appid == "start":
                name, icon = "开始", "start"
            elif appid in APPS:
                name, icon, _ = APPS[appid]
            else:
                continue
            btn = DockButton(shell, appid, name, icon)
            self.buttons[appid] = btn
            frame.pack_start(btn, False, False, 0)
        self.set_size_request(-1, 58)
        self.connect("size-allocate", self.on_size)

    def on_size(self, w, alloc):
        screen = Gdk.Screen.get_default()
        x = (screen.get_width() - alloc.width) // 2
        self.move(x, screen.get_height() - alloc.height - 16)

    def set_active_app(self, appid):
        for k, b in self.buttons.items():
            b.set_active(k == appid)


class MenuWindow(Gtk.Window):
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.POPUP)
        self.shell = shell
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_app_paintable(True)
        frame = Gtk.EventBox()
        frame.set_name("qiu-menu")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.set_border_width(14)
        frame.add(box)
        self.add(frame)

        title = Gtk.Label(label="QIUOS 0.2.0 · 所有应用")
        title.set_name("qiu-menu-title")
        title.set_xalign(0)
        box.pack_start(title, False, False, 6)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("搜索应用…")
        search.set_name("qiu-entry")
        search.connect("search-changed", self.on_search)
        box.pack_start(search, False, False, 8)
        self.search = search

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(280)
        self.grid = Gtk.FlowBox()
        self.grid.set_column_spacing(8)
        self.grid.set_row_spacing(8)
        self.grid.set_max_children_per_line(4)
        self.grid.set_selection_mode(Gtk.SelectionMode.NONE)
        scroll.add(self.grid)
        box.pack_start(scroll, True, True, 4)
        self._build_apps()

        sep = Gtk.Separator()
        box.pack_start(sep, False, False, 6)
        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        user = Gtk.Label(label=f"● {self.shell.cfg.get('user','qiu')}@{self.shell.cfg.get('hostname','qiuos')}")
        user.set_name("qiu-dim")
        foot.pack_start(user, False, False, 0)
        power = Gtk.Button(label="退出")
        power.set_name("qiu-btn")
        power.connect("clicked", lambda b: self.shell.quit())
        foot.pack_end(power, False, False, 0)
        box.pack_start(foot, False, False, 0)

    def _build_apps(self, query=""):
        self.grid.foreach(self.grid.remove)
        q = query.strip().lower()
        for appid, (name, icon, _) in APPS.items():
            if appid == "installer" and not is_live():
                continue
                if appid == "appstore" and not self.shell.cfg.get("store_enabled", False):
                    continue
            if q and q not in name.lower() and q not in appid:
                continue
            item = Gtk.EventBox()
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            img = Gtk.Image.new_from_pixbuf(T.icon_pixbuf(icon, T.FG, 32))
            lbl = Gtk.Label(label=name)
            lbl.set_name("qiu-app-name")
            v.pack_start(img, False, False, 0)
            v.pack_start(lbl, False, False, 0)
            item.add(v)
            item.connect("button-press-event", self.on_app, appid)
            self.grid.add(item)
        self.grid.show_all()

    def on_search(self, entry):
        self._build_apps(entry.get_text())

    def on_app(self, w, e, appid):
        if e.button == 1:
            self.shell.close_menu()
            self.shell.launch(appid)

    def position(self):
        screen = Gdk.Screen.get_default()
        w = screen.get_width()
        self.move(w - 420, 40)


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


class QiuShell:
    def __init__(self):
        self.cfg = load_config()
        self.running = {}
        self.active = None
        screen = Gdk.Screen.get_default()
        css_provider = Gtk.CssProvider()
        css_provider.load_from_data((T.GLOBAL_CSS + css()).encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            screen, css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.desktop = DesktopWindow(self)
        self.dock = DockWindow(self)
        self.menu = MenuWindow(self)
        self.desktop.show_all()
        self.dock.show_all()

        self.desktop.connect("destroy", Gtk.main_quit)

    def toggle_menu(self):
        if self.menu.get_visible():
            self.close_menu()
        else:
            self.menu.position()
            self.menu.show_all()
            self.menu.grab_add()

    def close_menu(self):
        if self.menu.get_visible():
            self.menu.hide()
            self.menu.grab_remove()

    def launch(self, appid):
        if appid not in APPS:
            return
        name, icon, script = APPS[appid]
        if script is None:
            self._launch_external(appid)
            return
        if appid in self.running:
            win = self.running[appid]
            if win:
                win.present()
                self.active = appid
                self.dock.set_active_app(appid)
            return
        path = os.path.join(APP_DIR, script)
        try:
            ns = {"__name__": "qiuapp", "__file__": path}
            with open(path, "r", encoding="utf-8") as f:
                code = compile(f.read(), path, "exec")
            exec(code, ns)
            create = ns.get("create_window")
            win = create(self) if create else None
            if win:
                win.connect("destroy", self.on_window_destroy, appid)
                win.show_all()
                self.running[appid] = win
                self.active = appid
                self.dock.set_active_app(appid)
        except Exception as e:
            self.show_error(f"启动 {name} 失败：{e}")

    def on_window_destroy(self, win, appid):
        self.running.pop(appid, None)
        if self.active == appid:
            self.active = None
            self.dock.set_active_app(None)

    def _launch_external(self, appid):
        # 浏览器等无原生实现的入口：给出提示（真实说明，非占位）
        self.show_error(f"{APPS[appid][0]} 的原生版本开发中；可用终端执行 xdg-open 打开外部程序。")

    def show_error(self, message):
        dlg = Gtk.MessageDialog(
            transient_for=None, flags=0,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK, text=message)
        dlg.set_name("qiu-menu")
        dlg.run()
        dlg.destroy()

    def quit(self):
        Gtk.main_quit()


def main():
    try:
        shell = QiuShell()
        print("[qiuos-shell] windows created, entering main loop", flush=True)
        Gtk.main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise


if __name__ == "__main__":
    main()
