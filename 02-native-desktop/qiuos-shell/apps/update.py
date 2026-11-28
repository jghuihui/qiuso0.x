"""QIUOS 系统更新 · 原生 GTK

调用 qiu-update 命令行完成：查版本 → 下载 ISO（断点续传）→ SHA-256 校验 →
备份用户文件 → qiu-install 重装（保留 /home）→ 重启进新系统。
"""

import os
import sys
import json
import threading
import subprocess

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import theme as T

CLI = "/usr/local/bin/qiu-update"

CSS = """
#qiu-upd-h1 { font-size: 17px; font-weight: 600; }
#qiu-upd-sub { font-size: 11.5px; }
#qiu-upd-card { background-color: rgba(255,255,255,0.035); border: 1px solid rgba(255,255,255,0.075); border-radius: 12px; padding: 16px; }
#qiu-upd-log { font-size: 11px; }
"""


def run_cli(args, timeout=3600):
    try:
        r = subprocess.run([CLI] + args, capture_output=True, text=True, timeout=timeout)
        out = (r.stdout or "").strip()
        if not out:
            return {"ok": r.returncode == 0, "err": (r.stderr or "")[-400:]}
        # qiu-update 默认输出格式化 JSON（多行），先整体解析，再退回末行
        for candidate in (out, out.splitlines()[-1]):
            try:
                data = json.loads(candidate)
                if isinstance(data, dict):
                    return data
            except Exception:
                continue
        return {"ok": r.returncode == 0, "error": out[-400:]}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def create_window(shell):
    win = Gtk.Window(title="系统更新 · QIUOS")
    win.set_default_size(640, 560)
    win.set_name("qiu-win")

    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:
        pass

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    root.set_border_width(22)
    win.add(root)

    head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    head.pack_start(Gtk.Image.new_from_pixbuf(T.icon_pixbuf("refresh", T.FG, 24)), False, False, 0)
    h = Gtk.Label(label="系统更新")
    h.set_name("qiu-upd-h1")
    h.set_xalign(0)
    head.pack_start(h, False, False, 0)
    root.pack_start(head, False, False, 0)

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    card.set_name("qiu-upd-card")
    self_ver = Gtk.Label(label="当前版本：读取中…")
    self_ver.set_xalign(0)
    self_ver.set_name("qiu-upd-sub")
    card.pack_start(self_ver, False, False, 0)
    latest_lbl = Gtk.Label(label="最新版本：未检查")
    latest_lbl.set_xalign(0)
    latest_lbl.set_name("qiu-upd-sub")
    card.pack_start(latest_lbl, False, False, 0)
    notes = Gtk.Label(label="")
    notes.set_xalign(0)
    notes.set_name("qiu-upd-sub")
    notes.set_line_wrap(True)
    notes.set_max_width_chars(64)
    card.pack_start(notes, False, False, 0)
    root.pack_start(card, False, False, 0)

    bar = Gtk.ProgressBar()
    bar.set_show_text(True)
    bar.set_text("待检查")
    root.pack_start(bar, False, False, 0)

    btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    b_check = Gtk.Button(label="检查更新")
    b_down = Gtk.Button(label="下载更新")
    b_apply = Gtk.Button(label="备份并重装")
    b_down.set_sensitive(False)
    b_apply.set_sensitive(False)
    btns.pack_end(b_apply, False, False, 0)
    btns.pack_end(b_down, False, False, 0)
    btns.pack_end(b_check, False, False, 0)
    root.pack_start(btns, False, False, 0)

    log = Gtk.TextView()
    log.set_editable(False)
    log.set_monospace(True)
    log.set_name("qiu-upd-log")
    log.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sw.add(log)
    root.pack_start(sw, True, True, 0)

    buf = log.get_buffer()
    state = {"latest": None}

    def say(text):
        buf.insert(buf.get_end_iter(), text.rstrip() + "\n")
        log.scroll_to_iter(buf.get_end_iter(), 0.0, False, 0, 0)

    def ver_text(v):
        return f"当前版本：{v}" if v else "当前版本：未知"

    # 初始化状态
    def init():
        r = run_cli(["status"], timeout=30)
        GLib.idle_add(lambda: self_ver.set_text(ver_text(r.get("current"))))
    threading.Thread(target=init, daemon=True).start()

    def do_check():
        b_check.set_sensitive(False)
        bar.set_text("检查中…")
        bar.pulse()

        def worker():
            r = run_cli(["check"], timeout=40)
            GLib.idle_add(lambda: on_check(r))

        threading.Thread(target=worker, daemon=True).start()

    def on_check(r):
        b_check.set_sensitive(True)
        if not r.get("ok"):
            bar.set_text("检查失败")
            say("检查失败：" + str(r.get("error") or r))
            return
        state["latest"] = r
        latest_lbl.set_text(f"最新版本：{r.get('latest')}（{r.get('releasedAt','')}）")
        notes.set_text(r.get("notes") or "")
        if r.get("hasUpdate"):
            bar.set_text(f"发现新版本 {r['latest']}")
            b_down.set_sensitive(True)
            say(f"发现更新 {r.get('current')} → {r.get('latest')}")
            st = r.get("size") or 0
            if st:
                say(f"镜像大小 {st // (1<<20)} MiB，SHA-256 {str(r.get('sha256'))[:16]}…")
        else:
            bar.set_text("已是最新版本")
            b_down.set_sensitive(False)
            say("已是最新版本，无需更新。")

    def do_download():
        b_down.set_sensitive(False)
        bar.set_fraction(0.0)
        bar.set_text("下载中…")
        say("开始下载镜像（支持断点续传）…")

        def worker():
            r = run_cli(["download"], timeout=7200)
            GLib.idle_add(lambda: on_download(r))

        threading.Thread(target=worker, daemon=True).start()

    def on_download(r):
        if r.get("ok"):
            bar.set_fraction(1.0)
            bar.set_text("下载与校验完成")
            say(f"已保存：{r.get('path')}")
            say(f"大小 {r.get('size',0) // (1<<20)} MiB，SHA-256 {str(r.get('sha256'))[:32]}…")
            b_apply.set_sensitive(True)
        else:
            bar.set_text("下载或校验失败")
            say("失败：" + str(r.get("error") or r))
            b_down.set_sensitive(True)

    def do_apply():
        dlg = Gtk.MessageDialog(
            transient_for=win, flags=0, message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK_CANCEL, text="确认重装系统？")
        dlg.format_secondary_text(
            "将先备份用户文件到 /var/lib/qiuos/backup，然后重新安装系统分区。\n"
            "此操作会擦除系统分区（保留备份），请确认已连接电源。")
        if dlg.run() != Gtk.ResponseType.OK:
            dlg.destroy()
            return
        dlg.destroy()
        b_apply.set_sensitive(False)
        bar.set_text("正在备份并重装…")
        bar.pulse()
        say("开始备份用户文件…")

        def worker():
            r = run_cli(["apply", "--yes"], timeout=7200)
            GLib.idle_add(lambda: on_apply(r))

        threading.Thread(target=worker, daemon=True).start()

    def on_apply(r):
        if r.get("ok"):
            bar.set_fraction(1.0)
            bar.set_text("重装完成，可重启")
            say("系统已重装，用户文件已备份。请重启进入新系统。")
            dlg = Gtk.MessageDialog(
                transient_for=win, flags=0, message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.OK, text="重装完成")
            dlg.format_secondary_text("现在重启进入新系统？")
            dlg.add_button("立即重启", Gtk.ResponseType.YES)
            resp = dlg.run()
            dlg.destroy()
            if resp == Gtk.ResponseType.YES:
                subprocess.Popen(["systemctl", "reboot"])
        else:
            bar.set_text("重装失败")
            say("失败：" + str(r.get("error") or r.get("output") or r))

    b_check.connect("clicked", lambda _b: do_check())
    b_down.connect("clicked", lambda _b: do_download())
    b_apply.connect("clicked", lambda _b: do_apply())

    win.show_all()
    do_check()
    return win
