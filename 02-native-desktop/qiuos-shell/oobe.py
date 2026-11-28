"""QIUOS 首次启动向导（OOBE）· 原生 GTK

流程：欢迎 → 语言 → 时区 → 账户 → 网络 → 驱动 → 环境选择 → 完成
真实写入：/etc/default/locale、/etc/localtime、useradd、wpa_supplicant、modprobe。
完成后写入 /var/lib/qiuos/oobe.json 与 oobe-done，会话脚本据此跳过。
"""

import os
import sys
import json
import time
import threading
import subprocess
import urllib.request
import urllib.error

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import theme as T

BACKEND = os.environ.get("QIUOS_BACKEND", "http://127.0.0.1:8890")
STATE_DIR = "/var/lib/qiuos"
STATE_FILE = os.path.join(STATE_DIR, "oobe.json")
DONE_FILE = os.path.join(STATE_DIR, "oobe-done")
VERSION = "0.2.0"

LANGUAGES = [("简体中文", "zh_CN.UTF-8"), ("English", "en_US.UTF-8")]
TIMEZONES = [
    ("中国 · 北京", "Asia/Shanghai"), ("中国 · 乌鲁木齐", "Asia/Urumqi"),
    ("中国 · 香港", "Asia/Hong_Kong"), ("中国 · 台北", "Asia/Taipei"),
    ("日本 · 东京", "Asia/Tokyo"), ("新加坡", "Asia/Singapore"),
    ("美国 · 纽约", "America/New_York"), ("美国 · 洛杉矶", "America/Los_Angeles"),
    ("英国 · 伦敦", "Europe/London"), ("德国 · 柏林", "Europe/Berlin"),
    ("UTC", "UTC"),
]

CSS = """
#qiu-oobe { background-color: #05070B; }
#qiu-oobe-side { background-color: #080B11; border-right: 1px solid rgba(255,255,255,0.075); }
#qiu-oobe label { color: #C8D2E2; }
#qiu-oobe-step { font-size: 12px; color: #67717F; }
#qiu-oobe-step-active { font-size: 12px; color: #7FB6F5; font-weight: 600; }
#qiu-oobe-h1 { font-size: 26px; font-weight: 300; color: #E8EEF7; }
#qiu-oobe-h2 { font-size: 15px; font-weight: 600; color: #E8EEF7; }
#qiu-oobe-desc { font-size: 12.5px; color: #98A4B6; }
#qiu-oobe-tiny { font-size: 11px; color: #67717F; }
#qiu-oobe-card { background-color: rgba(255,255,255,0.035); background-image: none;
  border: 1px solid rgba(255,255,255,0.075); border-radius: 12px; padding: 14px; }
#qiu-oobe-btn { background-image: none; background-color: rgba(127,182,245,0.18);
  border: 1px solid rgba(127,182,245,0.45); border-radius: 8px; padding: 7px 18px;
  color: #E8EEF7; font-weight: 600; }
#qiu-oobe-btn:hover { background-color: rgba(127,182,245,0.28); }
#qiu-oobe-btn:disabled { color: #4C5563; border-color: rgba(255,255,255,0.08); }
#qiu-oobe-ghost { background-image: none; background-color: transparent;
  border: 1px solid rgba(255,255,255,0.14); border-radius: 8px; padding: 7px 16px; color: #98A4B6; }
#qiu-oobe-ghost:hover { background-color: rgba(255,255,255,0.06); color: #E8EEF7; }
#qiu-oobe-entry { background-image: none; background-color: rgba(255,255,255,0.05);
  border: 1px solid rgba(255,255,255,0.10); border-radius: 8px; padding: 8px 10px;
  color: #E8EEF7; caret-color: #7FB6F5; }
#qiu-oobe-entry:focus { border-color: rgba(127,182,245,0.55); background-color: rgba(127,182,245,0.07); }
#qiu-oobe-net { padding: 9px 12px; border-radius: 8px; }
#qiu-oobe-net:hover { background-color: rgba(255,255,255,0.05); }
#qiu-oobe-sep { background-color: rgba(255,255,255,0.08); min-height: 1px; }
#qiu-oobe-scroll, #qiu-oobe-scroll viewport { background-color: transparent; background-image: none; }
#qiu-oobe-scroll scrollbar slider { background-color: rgba(255,255,255,0.14); border-radius: 6px; min-width: 6px; }
#qiu-oobe-nav { background-color: #05070B; border-top: 1px solid rgba(255,255,255,0.075); }
combobox button { background-image: none; background-color: rgba(255,255,255,0.05);
  border: 1px solid rgba(255,255,255,0.10); color: #E8EEF7; }
"""

STEPS = ["欢迎", "语言", "时区", "账户", "网络", "驱动", "环境选择", "完成"]


def api(path, payload=None, timeout=30):
    url = BACKEND + path
    data = json.dumps(payload or {}).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.loads(res.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)}


def sh(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


class OOBE:
    def __init__(self):
        self.data = {
            "language": "zh_CN.UTF-8", "timezone": "Asia/Shanghai",
            "username": "qiu", "fullname": "QIU 用户", "password": "",
            "wifi": None, "drivers": {}, "store_enabled": False,
        }
        self.wifi_nets = []

        self.win = Gtk.Window(title="QIUOS 初始设置")
        self.win.set_name("qiu-oobe")
        self.win.set_decorated(False)
        self.win.fullscreen()
        self.win.connect("destroy", Gtk.main_quit)
        self.win.connect("key-press-event", self.on_key)
        self.win.set_focus_on_map(True)

        provider = Gtk.CssProvider()
        try:
            provider.load_from_data((T.GLOBAL_CSS + CSS).encode("utf-8"))
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        except Exception:
            pass

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.win.add(root)

        # 左侧步骤
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        side.set_name("qiu-oobe-side")
        side.set_size_request(210, -1)
        side.set_border_width(28)
        logo = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("start", T.BLUE, 34))
        logo.set_halign(Gtk.Align.START)
        side.pack_start(logo, False, False, 0)
        brand = Gtk.Label(label="QIUOS")
        brand.set_xalign(0)
        brand.set_name("qiu-oobe-h2")
        side.pack_start(brand, False, False, 0)
        ver = Gtk.Label(label=f"版本 {VERSION} · 初始设置")
        ver.set_xalign(0)
        ver.set_name("qiu-oobe-tiny")
        side.pack_start(ver, False, False, 0)
        side.pack_start(Gtk.Separator(), False, False, 10)
        self.step_labels = []
        for name in STEPS:
            l = Gtk.Label(label=name)
            l.set_xalign(0)
            l.set_name("qiu-oobe-step")
            side.pack_start(l, False, False, 0)
            self.step_labels.append(l)
        root.pack_start(side, False, False, 0)

        # 右侧内容
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.pack_start(right, True, True, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
        self.stack.set_border_width(44)
        # 900x600 等小屏下页面内容可能高于可用区域；放入滚动区，保证底部导航始终可见
        self.stack_scroll = Gtk.ScrolledWindow()
        self.stack_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.stack_scroll.set_name("qiu-oobe-scroll")
        self.stack_scroll.add(self.stack)
        right.pack_start(self.stack_scroll, True, True, 0)

        self.pages = [
            self.page_welcome(), self.page_language(), self.page_timezone(),
            self.page_account(), self.page_network(), self.page_drivers(),
            self.page_environment(), self.page_done(),
        ]
        for i, p in enumerate(self.pages):
            self.stack.add_named(p, f"p{i}")

        # 底部导航
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        nav.set_border_width(20)
        nav.set_margin_end(30)
        nav.set_margin_bottom(8)
        nav.set_size_request(-1, 60)
        nav.set_name("qiu-oobe-nav")
        self.hint = Gtk.Label(label="")
        self.hint.set_xalign(0)
        self.hint.set_name("qiu-oobe-tiny")
        nav.pack_start(self.hint, True, True, 0)
        self.btn_back = Gtk.Button(label="上一步")
        self.btn_back.set_name("qiu-oobe-ghost")
        self.btn_next = Gtk.Button(label="继续")
        self.btn_next.set_name("qiu-oobe-btn")
        self.btn_back.connect("clicked", lambda _b: self.step(-1))
        self.btn_next.connect("clicked", lambda _b: self.step(1))
        nav.pack_start(self.btn_back, False, False, 0)
        nav.pack_start(self.btn_next, False, False, 0)
        right.pack_start(nav, False, False, 0)

        self.index = 0
        self.win.show_all()
        self.win.present()
        self.win.grab_focus()
        self.sync()

    def on_key(self, w, e):
        if e.keyval == Gdk.KEY_Escape:
            return True
        # 输入框里按回车 = 点“继续”，不必非得用鼠标点按钮
        if e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            focused = self.win.get_focus()
            if isinstance(focused, Gtk.Entry):
                self.step(1)
                return True
        return False

    # ---------- 页面 ----------
    def _page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        return box

    def _title(self, box, main, sub=None):
        h = Gtk.Label(label=main)
        h.set_name("qiu-oobe-h1")
        h.set_xalign(0)
        box.pack_start(h, False, False, 0)
        if sub:
            d = Gtk.Label(label=sub)
            d.set_name("qiu-oobe-desc")
            d.set_xalign(0)
            d.set_line_wrap(True)
            d.set_max_width_chars(56)
            box.pack_start(d, False, False, 0)

    def page_welcome(self):
        box = self._page()
        box.set_valign(Gtk.Align.CENTER)
        big = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("start", T.BLUE, 64))
        big.set_halign(Gtk.Align.START)
        box.pack_start(big, False, False, 0)
        self._title(box, "欢迎使用 QIUOS",
                    "原生桌面、真实终端、QIU Safe 安全策略。\n"
                    "接下来几步完成语言、账户与网络设置，之后随时可在「设置」中修改。")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.set_name("qiu-oobe-card")
        for line in ["内核 Linux 6.12 LTS · 原生 GTK3 桌面",
                     "已内置显卡 / 无线 / 蓝牙驱动与固件",
                     "所有系统操作经 QIU Safe 审计"]:
            l = Gtk.Label(label="· " + line)
            l.set_xalign(0)
            l.set_name("qiu-oobe-desc")
            card.pack_start(l, False, False, 0)
        box.pack_start(card, False, False, 6)
        return box

    def page_language(self):
        box = self._page()
        self._title(box, "选择语言", "影响系统界面与区域格式，稍后可改。")
        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.lang_buttons = []
        for label, code in LANGUAGES:
            b = Gtk.RadioButton.new_with_label_from_widget(
                self.lang_buttons[0] if self.lang_buttons else None, f"{label}  ({code})")
            b.connect("toggled", self.on_lang, code)
            group.pack_start(b, False, False, 0)
            self.lang_buttons.append(b)
        box.pack_start(group, False, False, 0)
        return box

    def on_lang(self, btn, code):
        if btn.get_active():
            self.data["language"] = code

    def page_timezone(self):
        box = self._page()
        self._title(box, "选择时区", "将写入 /etc/localtime。")
        store = Gtk.ListStore(str, str)
        for name, tz in TIMEZONES:
            store.append([name, tz])
        combo = Gtk.ComboBox(model=store)
        cell = Gtk.CellRendererText()
        combo.pack_start(cell, True)
        combo.add_attribute(cell, "text", 0)
        combo.set_active(0)
        self.tz_store = store
        combo.connect("changed", self.on_tz)
        box.pack_start(combo, False, False, 0)
        return box

    def on_tz(self, combo):
        it = combo.get_active_iter()
        if it:
            self.data["timezone"] = self.tz_store.get_value(it, 1)

    def page_account(self):
        box = self._page()
        self._title(box, "创建账户", "用于登录桌面与终端，密码以系统 shadow 机制存储。")
        grid = Gtk.Grid(row_spacing=10, column_spacing=12)
        rows = [("用户名", "username", "qiu"), ("显示名称", "fullname", "QIU 用户")]
        self.entries = {}
        for i, (label, key, default) in enumerate(rows):
            l = Gtk.Label(label=label)
            l.set_xalign(0)
            l.set_name("qiu-oobe-desc")
            grid.attach(l, 0, i, 1, 1)
            e = Gtk.Entry()
            e.set_text(default)
            e.set_name("qiu-oobe-entry")
            e.set_width_chars(26)
            e.connect("changed", self.on_entry, key)
            grid.attach(e, 1, i, 1, 1)
            self.entries[key] = e
        for i, (label, key) in enumerate([("密码", "password"), ("确认密码", "password2")], start=2):
            l = Gtk.Label(label=label)
            l.set_xalign(0)
            l.set_name("qiu-oobe-desc")
            grid.attach(l, 0, i, 1, 1)
            e = Gtk.Entry()
            e.set_visibility(False)
            e.set_name("qiu-oobe-entry")
            e.set_width_chars(26)
            e.connect("changed", self.on_entry, key)
            grid.attach(e, 1, i, 1, 1)
            self.entries[key] = e
        box.pack_start(grid, False, False, 0)
        show = Gtk.CheckButton(label="显示密码")
        show.set_name("qiu-oobe-tiny")
        show.connect("toggled", self.on_show_password)
        box.pack_start(show, False, False, 0)
        self.acct_hint = Gtk.Label(label="密码至少 6 位 · 可直接用 Tab 切换输入框，回车继续")
        self.acct_hint.set_xalign(0)
        self.acct_hint.set_name("qiu-oobe-tiny")
        box.pack_start(self.acct_hint, False, False, 0)
        return box

    def on_show_password(self, btn):
        visible = btn.get_active()
        for key in ("password", "password2"):
            if key in self.entries:
                self.entries[key].set_visibility(visible)

    def on_entry(self, entry, key):
        self.data[key] = entry.get_text()

    def page_network(self):
        box = self._page()
        self._title(box, "连接网络", "有线网卡自动取地址；无线可在此连接，也可进入系统后在「设置 → 网络」连接。")
        wired = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        wired.set_name("qiu-oobe-net")
        self.eth_icon = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("ethernet", T.FG, 20))
        wired.pack_start(self.eth_icon, False, False, 0)
        eth_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.eth_title = Gtk.Label(label="有线网络")
        self.eth_title.set_xalign(0)
        self.eth_desc = Gtk.Label(label="正在检测…")
        self.eth_desc.set_xalign(0)
        self.eth_desc.set_name("qiu-oobe-tiny")
        eth_col.pack_start(self.eth_title, False, False, 0)
        eth_col.pack_start(self.eth_desc, False, False, 0)
        wired.pack_start(eth_col, True, True, 0)
        self.eth_btn = Gtk.Button(label="连接")
        self.eth_btn.set_name("qiu-oobe-ghost")
        self.eth_btn.connect("clicked", lambda _b: self.connect_eth(True))
        wired.pack_start(self.eth_btn, False, False, 0)
        box.pack_start(wired, False, False, 0)
        sep = Gtk.Separator()
        sep.set_name("qiu-oobe-sep")
        box.pack_start(sep, False, False, 6)
        self.net_list = Gtk.ListBox()
        self.net_list.set_selection_mode(Gtk.SelectionMode.NONE)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(230)
        sw.add(self.net_list)
        box.pack_start(sw, True, True, 0)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.wifi_status = Gtk.Label(label="尚未扫描")
        self.wifi_status.set_xalign(0)
        self.wifi_status.set_name("qiu-oobe-tiny")
        btn = Gtk.Button(label="扫描无线网络")
        btn.set_name("qiu-oobe-ghost")
        btn.connect("clicked", lambda _b: self.scan_wifi(btn))
        row.pack_start(self.wifi_status, True, True, 0)
        row.pack_start(btn, False, False, 0)
        box.pack_start(row, False, False, 0)
        return box

    def auto_wired(self):
        """进入网络页时自动尝试有线 DHCP（失败不阻塞流程）。"""
        if getattr(self, "_eth_tried", False):
            return
        self._eth_tried = True

        def worker():
            st = api("/api/net/eth/status", None, timeout=12)
            if st.get("ok") and st.get("connected"):
                GLib.idle_add(lambda: self.fill_eth(st))
            elif st.get("ok") and st.get("interfaces"):
                r = api("/api/net/eth/connect", {}, timeout=40)
                GLib.idle_add(lambda: self.fill_eth(r if r.get("ok") else st))
            else:
                GLib.idle_add(lambda: self.fill_eth(st))

        threading.Thread(target=worker, daemon=True).start()

    def connect_eth(self, manual=False):
        self.eth_btn.set_sensitive(False)
        self.eth_desc.set_text("正在获取地址…")

        def worker():
            r = api("/api/net/eth/connect", {}, timeout=45)
            GLib.idle_add(lambda: self.fill_eth(r))

        threading.Thread(target=worker, daemon=True).start()

    def fill_eth(self, r):
        try:
            self.eth_btn.set_sensitive(True)
        except Exception:
            pass
        ifaces = r.get("interfaces") or []
        name = r.get("interface") or (ifaces[0] if ifaces else "")
        if not ifaces and not name:
            self.eth_title.set_text("有线网络")
            self.eth_desc.set_text("没有检测到有线网卡")
            self.eth_btn.set_sensitive(False)
            return
        self.eth_title.set_text(f"有线网络 · {name}")
        if r.get("connected"):
            ip = r.get("ip") or ""
            self.eth_desc.set_text(f"已连接{f' · {ip}' if ip else ''}")
            self.eth_btn.set_label("重新获取")
            self.data["eth"] = {"interface": name, "ip": ip}
        else:
            self.eth_desc.set_text(r.get("error") or "未连接（检查网线或 DHCP）")
            self.eth_btn.set_label("连接")
            self.data.pop("eth", None)

    def scan_wifi(self, btn):
        btn.set_sensitive(False)
        self.wifi_status.set_text("扫描中…")

        def worker():
            r = api("/api/net/wifi/scan", None, timeout=45)
            GLib.idle_add(lambda: self.fill_wifi(r, btn))

        threading.Thread(target=worker, daemon=True).start()

    def fill_wifi(self, r, btn):
        btn.set_sensitive(True)
        for ch in self.net_list.get_children():
            self.net_list.remove(ch)
        nets = r.get("networks") or []
        if not r.get("ok") or not nets:
            self.wifi_status.set_text(r.get("error") or "未发现无线网络（可能没有无线网卡）")
            self.net_list.show_all()
            return
        self.wifi_status.set_text(f"发现 {len(nets)} 个网络")
        for n in nets:
            self.net_list.add(self.wifi_row(n))
        self.net_list.show_all()

    def wifi_row(self, net):
        row = Gtk.ListBoxRow()
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.set_name("qiu-oobe-net")
        ic = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("wifi", T.FG if net.get("signal", -100) > -70 else T.FG3, 20))
        box.pack_start(ic, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        s = Gtk.Label(label=net["ssid"])
        s.set_xalign(0)
        d = Gtk.Label(label=f"{net.get('signalLabel','')} · {'加密' if net.get('secure') else '开放'}")
        d.set_xalign(0)
        d.set_name("qiu-oobe-tiny")
        col.pack_start(s, False, False, 0)
        col.pack_start(d, False, False, 0)
        box.pack_start(col, True, True, 0)
        b = Gtk.Button(label="连接")
        b.set_name("qiu-oobe-ghost")
        b.connect("clicked", lambda _x, n=net: self.connect_wifi(n))
        box.pack_start(b, False, False, 0)
        row.add(box)
        return row

    def connect_wifi(self, net):
        psk = ""
        if net.get("secure"):
            dlg = Gtk.Dialog(title=f"连接 {net['ssid']}", parent=self.win, flags=0)
            dlg.add_button("取消", Gtk.ResponseType.CANCEL)
            dlg.add_button("连接", Gtk.ResponseType.OK)
            e = Gtk.Entry()
            e.set_visibility(False)
            e.set_placeholder_text("Wi-Fi 密码")
            e.set_name("qiu-oobe-entry")
            e.set_margin_top(8)
            e.set_margin_bottom(8)
            dlg.get_content_area().add(e)
            dlg.show_all()
            if dlg.run() != Gtk.ResponseType.OK:
                dlg.destroy()
                return
            psk = e.get_text()
            dlg.destroy()
        self.wifi_status.set_text(f"正在连接 {net['ssid']} …")

        def worker():
            r = api("/api/net/wifi/connect",
                    {"ssid": net["ssid"], "password": psk}, timeout=70)
            GLib.idle_add(lambda: self.wifi_done(net, r))

        threading.Thread(target=worker, daemon=True).start()

    def wifi_done(self, net, r):
        if r.get("ok"):
            self.data["wifi"] = {"ssid": net["ssid"], "ip": r.get("ip", "")}
            self.wifi_status.set_text(f"已连接 {net['ssid']}  IP {r.get('ip','')}")
        else:
            self.wifi_status.set_text("连接失败：" + (r.get("error") or "未知错误")[:80])

    def page_drivers(self):
        box = self._page()
        self._title(box, "硬件与驱动", "已随系统打包显卡 / 无线 / 蓝牙驱动与固件。")
        self.drv_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.drv_card.set_name("qiu-oobe-card")
        self.drv_detail = Gtk.Label(label="正在检查…")
        self.drv_detail.set_xalign(0)
        self.drv_detail.set_name("qiu-oobe-desc")
        self.drv_detail.set_line_wrap(True)
        self.drv_card.pack_start(self.drv_detail, False, False, 0)
        box.pack_start(self.drv_card, False, False, 0)
        self.drv_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.pack_start(self.drv_list, False, False, 0)
        return box

    def load_drivers(self):
        def worker():
            r = api("/api/drivers", None, timeout=60)
            GLib.idle_add(lambda: self.fill_drivers(r))

        threading.Thread(target=worker, daemon=True).start()

    def fill_drivers(self, r):
        s = r.get("summary") or {}
        if not r.get("ok"):
            self.drv_detail.set_text("硬件服务暂不可用（qiuosd 未就绪）。\n"
                                     "可跳过此步，进入系统后在「驱动与硬件」中查看。")
            return
        self.data["drivers"] = s
        self.drv_detail.set_text(
            f"内核 {s.get('kernel','?')} · 设备 {s.get('total',0)} 个\n"
            f"显卡 {s.get('gpu',0)} · 无线 {s.get('wifi',0)} · 有线 {s.get('ethernet',0)} · 蓝牙 {s.get('bluetooth',0)}\n"
            f"驱动就绪 {s.get('ready',0)} · 可安装 {s.get('available',0)} · 固件文件 {s.get('firmwareFiles',0)} 个")
        for ch in self.drv_list.get_children():
            self.drv_list.remove(ch)
        for d in (r.get("devices") or [])[:8]:
            l = Gtk.Label(label=f"· {d.get('kindLabel','')} {d.get('vendor','')} "
                                f"{d.get('deviceId','')} — {d.get('stateLabel','')}")
            l.set_xalign(0)
            l.set_name("qiu-oobe-tiny")
            self.drv_list.pack_start(l, False, False, 0)
        self.drv_list.show_all()

    def page_environment(self):
        box = self._page()
        self._title(box, "环境选择", "可勾选需要预装的开发环境；应用商店默认不勾选，勾选后开机显示入口并可联网下载。")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.set_name("qiu-oobe-card")
        self.store_check = Gtk.CheckButton(label="预装星火应用商店（Python / GCC / Java 等联网下载）")
        self.store_check.set_active(False)
        self.store_check.connect("toggled", self.on_store_toggled)
        card.pack_start(self.store_check, False, False, 0)
        store_hint = Gtk.Label(label="未勾选时桌面不显示商店入口；进入系统后仍可在终端使用 apt。")
        store_hint.set_name("qiu-oobe-tiny")
        store_hint.set_xalign(0)
        card.pack_start(store_hint, False, False, 0)
        box.pack_start(card, False, False, 8)
        env_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        env_card.set_name("qiu-oobe-card")
        for line in [
            "QIU++ 编译器 qiuc（Linux C 后端 → ELF）与 QIU++ IDE",
            "系统监视器 · 图片查看器 · 驱动与硬件",
            "Python / GCC / Java 等开发环境由星火商店联网安装",
        ]:
            l = Gtk.Label(label="· " + line)
            l.set_name("qiu-oobe-desc")
            l.set_xalign(0)
            env_card.pack_start(l, False, False, 0)
        box.pack_start(env_card, False, False, 0)
        return box
    
    def on_store_toggled(self, btn):
        self.data["store_enabled"] = btn.get_active()
    
    def page_done(self):
        box = self._page()
        box.set_valign(Gtk.Align.CENTER)
        ic = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("check", T.GREEN, 44))
        ic.set_halign(Gtk.Align.START)
        box.pack_start(ic, False, False, 0)
        self._title(box, "准备就绪", "点击「进入桌面」开始使用 QIUOS。")
        self.summary = Gtk.Label(label="")
        self.summary.set_xalign(0)
        self.summary.set_name("qiu-oobe-desc")
        box.pack_start(self.summary, False, False, 0)
        return box

    # ---------- 流程控制 ----------
    def sync(self):
        for i, l in enumerate(self.step_labels):
            l.set_name("qiu-oobe-step-active" if i == self.index else "qiu-oobe-step")
        self.stack.set_visible_child_name(f"p{self.index}")
        self.btn_back.set_sensitive(self.index > 0)
        last = self.index == len(self.pages) - 1
        self.btn_next.set_label("进入桌面" if last else "继续")
        if self.index == 4:
            self.auto_wired()
        if self.index == 5 and not self.data.get("drivers"):
            self.load_drivers()
        if self.index == 7:
            if self.data.get("wifi"):
                net = f"无线 {self.data['wifi']['ssid']}"
            elif self.data.get("eth"):
                net = f"有线 {self.data['eth'].get('interface','')} {self.data['eth'].get('ip','')}".strip()
            else:
                net = "未连接"
            self.summary.set_text(
                f"语言：{self.data['language']}\n"
                f"时区：{self.data['timezone']}\n"
                f"账户：{self.data['username']}（{self.data.get('fullname','')}）\n"
                f"网络：{net}")
        self.hint.set_text("")
        # 关键：切页后把键盘焦点交给当前页第一个输入控件，否则键盘事件进不来
        target = None
        if self.index == 1 and getattr(self, "lang_buttons", None):
            target = self.lang_buttons[0]
        elif self.index == 3:
            target = self.entries.get("username")
        if target is not None:
            GLib.idle_add(target.grab_focus)

    def validate(self):
        if self.index == 3:
            u = (self.data.get("username") or "").strip()
            p1 = self.entries["password"].get_text()
            p2 = self.entries["password2"].get_text()
            if not u or len(u) < 2:
                self.hint.set_text("用户名至少 2 个字符")
                return False
            if not u.replace("_", "").replace("-", "").isalnum():
                self.hint.set_text("用户名只能包含字母、数字、下划线与连字符")
                return False
            if len(p1) < 6:
                self.hint.set_text("密码至少 6 位")
                return False
            if p1 != p2:
                self.hint.set_text("两次输入的密码不一致")
                return False
            self.data["password"] = p1
        return True

    def step(self, delta):
        if delta > 0 and not self.validate():
            return
        if self.index == len(self.pages) - 1 and delta > 0:
            self.finish()
            return
        self.index = max(0, min(len(self.pages) - 1, self.index + delta))
        self.sync()

    # ---------- 落盘 ----------
    def apply_system(self):
        """真实写入系统配置。"""
        logs = []
        lang = self.data["language"]
        try:
            with open("/etc/default/locale", "w") as f:
                f.write(f'LANG="{lang}"\nLANGUAGE="{lang}"\n')
            logs.append("locale 已写入")
        except Exception as e:
            logs.append(f"locale 失败: {e}")
        tz = self.data["timezone"]
        try:
            src = f"/usr/share/zoneinfo/{tz}"
            if os.path.exists(src):
                if os.path.islink("/etc/localtime") or os.path.exists("/etc/localtime"):
                    os.remove("/etc/localtime")
                os.symlink(src, "/etc/localtime")
                logs.append("时区已设置")
            else:
                logs.append(f"时区文件缺失: {tz}")
        except Exception as e:
            logs.append(f"时区失败: {e}")
        # 建用户
        user = self.data["username"]
        pwd = self.data["password"]
        if user and pwd:
            rc, out = sh(["id", "-u", user], 6)
            if rc != 0:
                rc2, out2 = sh(["useradd", "-m", "-s", "/bin/bash",
                                "-c", self.data.get("fullname", user), user], 20)
                logs.append("已创建用户 " + user if rc2 == 0 else "useradd 失败: " + out2[:80])
            else:
                logs.append("用户已存在: " + user)
            try:
                p = subprocess.run(["chpasswd"], input=f"{user}:{pwd}", text=True,
                                   capture_output=True, timeout=10)
                logs.append("密码已设置" if p.returncode == 0 else "chpasswd 失败: " + p.stderr[:80])
            except Exception as e:
                logs.append(f"密码失败: {e}")
            # sudo 组
            sh(["usermod", "-aG", "sudo", user], 8)
        return logs

    def finish(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        logs = self.apply_system()
        # 把账户信息写入桌面配置，桌面顶栏/开始菜单据此显示
        try:
            cfg_path = os.path.join(STATE_DIR, "desktop.json")
            cfg = {}
            if os.path.exists(cfg_path):
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
            cfg["user"] = self.data.get("username") or cfg.get("user", "qiu")
            cfg["fullname"] = self.data.get("fullname") or cfg.get("fullname", "")
            cfg.setdefault("hostname", "qiuos")
            cfg.setdefault("accent", "#7FB6F5")
            cfg["store_enabled"] = bool(self.data.get("store_enabled", False))
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=1)
            logs.append("桌面配置已更新")
        except Exception as e:
            logs.append(f"桌面配置失败: {e}")
        self.data["finishedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.data["logs"] = logs
        try:
            with open(STATE_FILE, "w") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            with open(DONE_FILE, "w") as f:
                f.write(self.data["finishedAt"] + "\n")
        except Exception:
            pass
        print("[oobe] 完成：" + "; ".join(logs), flush=True)
        self.win.destroy()


def main():
    OOBE()
    Gtk.main()


if __name__ == "__main__":
    main()
