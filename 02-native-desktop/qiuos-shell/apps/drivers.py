"""QIUOS 驱动与硬件 · 枚举真实硬件、加载内核模块、检查固件（原生 GTK）。

数据源：qiuosd /api/drivers（后端读 /sys 与 dmesg，modprobe 真实加载）。
"""

import os
import sys
import json
import threading
import urllib.request
import urllib.error

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import theme as T

BACKEND = os.environ.get("QIUOS_BACKEND", "http://127.0.0.1:8890")

KIND_ICON = {"gpu": "gpu", "wifi": "wifi", "ethernet": "ethernet", "bluetooth": "bluetooth"}
FILTERS = [("全部", None), ("显卡", "gpu"), ("无线", "wifi"),
           ("有线", "ethernet"), ("蓝牙", "bluetooth")]

CSS = """
#qiu-drv-head { padding: 18px 20px 10px 20px; }
#qiu-drv-title { font-size: 17px; font-weight: 600; }
#qiu-drv-sub { font-size: 11.5px; }
#qiu-drv-badge { font-size: 11px; padding: 2px 8px; border-radius: 9px; }
#qiu-drv-row { padding: 10px 12px; border-radius: 8px; }
#qiu-drv-vendor { font-size: 13px; font-weight: 600; }
#qiu-drv-meta { font-size: 11px; }
#qiu-drv-state-ready { color: #7FC9A6; font-size: 11px; }
#qiu-drv-state-avail { color: #7FB6F5; font-size: 11px; }
#qiu-drv-state-warn { color: #E0C08F; font-size: 11px; }
#qiu-drv-state-bad { color: #F08B8B; font-size: 11px; }
"""


def api(path, payload=None, timeout=40):
    url = BACKEND + path
    data = json.dumps(payload or {}).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"ok": False, "error": "HTTP " + str(e.code)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _state_class(state):
    return {"ready": "qiu-drv-state-ready", "available": "qiu-drv-state-avail",
            "firmware-missing": "qiu-drv-state-warn",
            "unsupported": "qiu-drv-state-bad"}.get(state, "qiu-drv-state-bad")


def create_window(shell):
    win = Gtk.Window(title="驱动与硬件 · QIUOS")
    win.set_default_size(780, 600)
    win.set_name("qiu-win")

    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:
        pass

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.add(root)

    # ---- 头部 ----
    head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    head.set_name("qiu-drv-head")
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    ic = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("chip", T.FG, 26))
    row.pack_start(ic, False, False, 0)
    title = Gtk.Label(label="驱动与硬件")
    title.set_name("qiu-drv-title")
    title.set_xalign(0)
    row.pack_start(title, False, False, 0)
    badge = Gtk.Label(label="扫描中…")
    badge.set_name("qiu-drv-badge")
    row.pack_end(badge, False, False, 0)
    head.pack_start(row, False, False, 0)
    sub = Gtk.Label(label="枚举 PCI / USB 硬件，匹配内核模块与固件")
    sub.set_name("qiu-drv-sub")
    sub.set_xalign(0)
    head.pack_start(sub, False, False, 0)
    root.pack_start(head, False, False, 0)

    # ---- 过滤条 ----
    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    bar.set_margin_start(20)
    bar.set_margin_end(20)
    bar.set_margin_bottom(8)
    buttons = {}
    current = {"kind": None}

    stack = Gtk.Stack()
    stack.set_transition_type(Gtk.StackTransitionType.NONE)
    listbox = Gtk.ListBox()
    listbox.set_selection_mode(Gtk.SelectionMode.NONE)
    listbox.set_name("qiu-list")
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.add(listbox)
    scroll.set_vexpand(True)

    def apply_filter(kind):
        current["kind"] = kind
        for k, b in buttons.items():
            b.set_relief(Gtk.ReliefStyle.NORMAL if k == kind else Gtk.ReliefStyle.NONE)
        refresh_list()

    for label, kind in FILTERS:
        b = Gtk.Button(label=label)
        b.set_relief(Gtk.ReliefStyle.NONE)
        b.connect("clicked", lambda _b, k=kind: apply_filter(k))
        bar.pack_start(b, False, False, 0)
        buttons[kind] = b
    buttons[None].set_relief(Gtk.ReliefStyle.NORMAL)
    root.pack_start(bar, False, False, 0)
    root.pack_start(scroll, True, True, 0)

    # ---- 底部操作 ----
    foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    foot.set_margin_start(20)
    foot.set_margin_end(20)
    foot.set_margin_top(10)
    foot.set_margin_bottom(14)
    status = Gtk.Label(label="")
    status.set_xalign(0)
    status.set_name("qiu-drv-meta")
    status.set_ellipsize(3)
    foot.pack_start(status, True, True, 0)

    btn_all = Gtk.Button(label="一键安装可用驱动")
    btn_fw = Gtk.Button(label="固件状态")
    btn_refresh = Gtk.Button(label="刷新")
    foot.pack_start(btn_fw, False, False, 0)
    foot.pack_start(btn_refresh, False, False, 0)
    foot.pack_start(btn_all, False, False, 0)
    root.pack_start(foot, False, False, 0)

    state = {"devices": [], "summary": {}, "firmware": []}

    def set_status(text):
        status.set_text(text)

    def refresh_list():
        for ch in listbox.get_children():
            listbox.remove(ch)
        devs = state["devices"]
        kind = current["kind"]
        shown = [d for d in devs if kind is None or d.get("kind") == kind]
        if not shown:
            empty = Gtk.Label(label="没有匹配的设备")
            empty.set_name("qiu-drv-meta")
            empty.set_margin_top(24)
            empty.set_margin_bottom(24)
            listbox.add(empty)
            listbox.show_all()
            return
        for d in shown:
            listbox.add(make_row(d))
        listbox.show_all()

    def make_row(dev):
        row = Gtk.ListBoxRow()
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        inner.set_name("qiu-drv-row")
        icon_name = KIND_ICON.get(dev.get("kind"), "chip")
        color = T.GREEN if dev.get("state") == "ready" else (
            T.BLUE if dev.get("state") == "available" else T.AMBER)
        img = Gtk.Image.new_from_pixbuf(T.icon_pixbuf(icon_name, color, 26))
        img.set_valign(Gtk.Align.CENTER)
        inner.pack_start(img, False, False, 0)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        name = Gtk.Label(label=f"{dev.get('vendor','')} {dev.get('deviceId','')}".strip())
        name.set_name("qiu-drv-vendor")
        name.set_xalign(0)
        col.pack_start(name, False, False, 0)
        meta_txt = " · ".join(x for x in [
            dev.get("kindLabel", ""), dev.get("clsLabel", ""),
            dev.get("slot", ""),
            ("驱动 " + dev["driver"]) if dev.get("driver") else "未加载驱动",
            dev.get("note", ""),
        ] if x)
        meta = Gtk.Label(label=meta_txt)
        meta.set_name("qiu-drv-meta")
        meta.set_xalign(0)
        meta.set_ellipsize(3)
        col.pack_start(meta, False, False, 0)
        inner.pack_start(col, True, True, 0)

        st = Gtk.Label(label=dev.get("stateLabel", ""))
        st.set_name(_state_class(dev.get("state")))
        st.set_valign(Gtk.Align.CENTER)
        inner.pack_start(st, False, False, 0)

        if dev.get("state") == "available" and dev.get("candidates"):
            mod = dev["candidates"][0]
            b = Gtk.Button(label="安装 " + mod)
            b.set_valign(Gtk.Align.CENTER)
            b.connect("clicked", lambda _x, m=mod: do_load(m))
            inner.pack_start(b, False, False, 0)
        elif dev.get("driver"):
            b = Gtk.Button(label="重载")
            b.set_valign(Gtk.Align.CENTER)
            b.connect("clicked", lambda _x, m=dev["driver"]: do_reload(m))
            inner.pack_start(b, False, False, 0)

        row.add(inner)
        return row

    def do_load(module):
        set_status(f"正在加载 {module} …")

        def worker():
            r = api("/api/drivers/load", {"module": module}, timeout=30)
            msg = f"{module}: {r.get('output') or r.get('error') or ('成功' if r.get('ok') else '失败')}"
            GLib.idle_add(lambda: (set_status(msg), refresh()))

        threading.Thread(target=worker, daemon=True).start()

    def do_reload(module):
        set_status(f"正在重载 {module} …")

        def worker():
            r = api("/api/drivers/reload", {"module": module}, timeout=40)
            msg = f"{module} 重载: {r.get('output') or r.get('error') or ('成功' if r.get('ok') else '失败')}"
            GLib.idle_add(lambda: (set_status(msg), refresh()))

        threading.Thread(target=worker, daemon=True).start()

    def apply_all():
        set_status("正在为所有可安装设备加载驱动 …")

        def worker():
            r = api("/api/drivers/apply-all", {}, timeout=90)
            res = r.get("results") or []
            okn = sum(1 for x in res if x.get("ok"))
            msg = f"完成：{okn}/{len(res)} 个模块加载成功" if res else "没有需要安装的驱动"
            GLib.idle_add(lambda: (set_status(msg), refresh()))

        threading.Thread(target=worker, daemon=True).start()

    def show_firmware():
        fw = state.get("firmware") or []
        dlg = Gtk.Dialog(title="固件状态", parent=win, flags=0)
        dlg.set_default_size(520, 340)
        dlg.add_button("关闭", Gtk.ResponseType.CLOSE)
        box = dlg.get_content_area()
        box.set_border_width(14)
        s = (state.get("summary") or {})
        head_lbl = Gtk.Label(label=f"已打包固件文件：{s.get('firmwareFiles', 0)} 个\n"
                                   f"缺失固件条目：{len(fw)} 个")
        head_lbl.set_xalign(0)
        box.pack_start(head_lbl, False, False, 0)
        tv = Gtk.TextView()
        tv.set_editable(False)
        tv.set_monospace(True)
        buf = tv.get_buffer()
        if fw:
            lines = [f"{x['firmware']}   {'已存在' if x['present'] else '缺失'}" for x in fw]
        else:
            lines = ["没有检测到固件加载失败。"]
        buf.set_text("\n".join(lines))
        sw = Gtk.ScrolledWindow()
        sw.add(tv)
        box.pack_start(sw, True, True, 0)
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def refresh():
        set_status("正在扫描硬件 …")

        def worker():
            r = api("/api/drivers", None, timeout=60)
            GLib.idle_add(lambda: apply_data(r))

        threading.Thread(target=worker, daemon=True).start()

    def apply_data(r):
        if not r.get("ok"):
            badge.set_text("扫描失败")
            set_status(r.get("error") or "无法连接后端")
            return
        state["devices"] = r.get("devices") or []
        state["summary"] = r.get("summary") or {}
        state["firmware"] = r.get("firmware") or []
        s = state["summary"]
        badge.set_text(f"就绪 {s.get('ready',0)} · 可装 {s.get('available',0)} · "
                       f"固件缺失 {s.get('firmwareMissing',0)}")
        set_status(f"内核 {s.get('kernel','?')} · 设备 {s.get('total',0)} 个 · "
                   f"固件文件 {s.get('firmwareFiles',0)} 个"
                   + ("（演练模式）" if r.get("dryRun") else ""))
        refresh_list()

    btn_all.connect("clicked", lambda _b: apply_all())
    btn_fw.connect("clicked", lambda _b: show_firmware())
    btn_refresh.connect("clicked", lambda _b: refresh())

    win.show_all()
    refresh()
    return win
