"""QIU Safe 安全中心 · 原生 GTK

数据源 qiuosd /api/safe/*：实时统计、规则目录、审计日志、总开关。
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

CSS = """
#qiu-safe-h1 { font-size: 17px; font-weight: 600; }
#qiu-safe-sub { font-size: 11.5px; }
#qiu-safe-stat { font-size: 22px; font-weight: 300; }
#qiu-safe-cat { font-size: 11px; }
#qiu-safe-sev-critical { color: #F08B8B; font-size: 11px; }
#qiu-safe-sev-high { color: #E0C08F; font-size: 11px; }
#qiu-safe-sev-medium { color: #7FB6F5; font-size: 11px; }
"""


def api(path, payload=None, timeout=20):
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


CAT_LABELS = {
    "disk-format": "磁盘格式化", "malicious-script": "恶意脚本",
    "dangerous-delete": "危险删除", "sensitive-op": "敏感操作",
    "driver": "驱动模块", "system-install": "系统安装",
    "privacy": "凭据隐私",
}


def create_window(shell):
    win = Gtk.Window(title="QIU Safe · 安全中心")
    win.set_default_size(720, 580)
    win.set_name("qiu-win")

    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:
        pass

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    root.set_border_width(20)
    win.add(root)

    head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    head.pack_start(Gtk.Image.new_from_pixbuf(T.icon_pixbuf("shield", T.GREEN, 26)), False, False, 0)
    h = Gtk.Label(label="QIU Safe")
    h.set_name("qiu-safe-h1")
    h.set_xalign(0)
    head.pack_start(h, False, False, 0)
    sub = Gtk.Label(label="命令审计 · 危险操作拦截")
    sub.set_name("qiu-safe-sub")
    sub.set_xalign(0)
    head.pack_start(sub, False, False, 0)
    switch = Gtk.Switch()
    switch.set_valign(Gtk.Align.CENTER)
    head.pack_end(switch, False, False, 0)
    root.pack_start(head, False, False, 0)

    stats_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=26)
    stats_labels = {}
    for key, label in [("checked", "检查"), ("blocked", "拦截"),
                       ("confirmed", "待确认"), ("allowed", "放行")]:
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        v = Gtk.Label(label="0")
        v.set_name("qiu-safe-stat")
        v.set_xalign(0)
        k = Gtk.Label(label=label)
        k.set_name("qiu-safe-cat")
        k.set_xalign(0)
        col.pack_start(v, False, False, 0)
        col.pack_start(k, False, False, 0)
        stats_box.pack_start(col, False, False, 0)
        stats_labels[key] = v
    root.pack_start(stats_box, False, False, 0)

    nb = Gtk.Notebook()
    root.pack_start(nb, True, True, 0)

    # 规则
    rules_scroll = Gtk.ScrolledWindow()
    rules_list = Gtk.ListBox()
    rules_list.set_selection_mode(Gtk.SelectionMode.NONE)
    rules_scroll.add(rules_list)
    nb.append_page(rules_scroll, Gtk.Label(label="防护规则"))

    # 日志
    log_scroll = Gtk.ScrolledWindow()
    log_view = Gtk.TextView()
    log_view.set_editable(False)
    log_view.set_monospace(True)
    log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    log_scroll.add(log_view)
    nb.append_page(log_scroll, Gtk.Label(label="审计日志"))

    def refresh():
        def worker():
            st = api("/api/safe/stats")
            rules = api("/api/safe/rules")
            audit = api("/api/safe/audit?limit=60")
            GLib.idle_add(lambda: fill(st, rules, audit))
        threading.Thread(target=worker, daemon=True).start()

    def fill(st, rules, audit):
        stats_labels["checked"].set_text(str(st.get("checked", st.get("total", 0))))
        stats_labels["blocked"].set_text(str(st.get("blocked", 0)))
        stats_labels["confirmed"].set_text(str(st.get("confirmed", st.get("confirm", 0))))
        stats_labels["allowed"].set_text(str(st.get("allowed", 0)))
        switch.set_active(bool(rules.get("enabled", True)))

        for ch in rules_list.get_children():
            rules_list.remove(ch)
        for r in rules.get("rules", [])[:80]:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.set_border_width(7)
            cat = Gtk.Label(label=CAT_LABELS.get(r.get("category"), r.get("category", "")))
            cat.set_name("qiu-safe-cat")
            cat.set_width_chars(10)
            cat.set_xalign(0)
            box.pack_start(cat, False, False, 0)
            sev = Gtk.Label(label={"critical": "严重", "high": "高", "medium": "中"}.get(
                r.get("severity"), r.get("severity", "")))
            sev.set_name("qiu-safe-sev-" + str(r.get("severity", "medium")))
            sev.set_width_chars(4)
            box.pack_start(sev, False, False, 0)
            desc = Gtk.Label(label=r.get("description", ""))
            desc.set_xalign(0)
            desc.set_ellipsize(3)
            box.pack_start(desc, True, True, 0)
            rid = Gtk.Label(label=r.get("id", ""))
            rid.set_name("qiu-safe-cat")
            box.pack_end(rid, False, False, 0)
            row.add(box)
            rules_list.add(row)
        rules_list.show_all()

        buf = log_view.get_buffer()
        recs = audit.get("records", [])
        lines = []
        for r in recs:
            ts = str(r.get("time", ""))[:19].replace("T", " ")
            verdict = {"allow": "放行", "block": "拦截", "confirm": "待确认"}.get(
                r.get("verdict", ""), r.get("verdict", ""))
            cmd = str(r.get("command", ""))[:90]
            lines.append(f"{ts}  [{verdict}]  {cmd}")
        buf.set_text("\n".join(lines) if lines else "暂无审计记录。")

    def on_toggle(sw, _g):
        api("/api/safe/toggle", {"enabled": sw.get_active()})
        refresh()

    switch.connect("notify::active", on_toggle)

    win.show_all()
    refresh()
    return win
