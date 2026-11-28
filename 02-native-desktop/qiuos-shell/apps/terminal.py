"""QIUOS 原生终端 · 对接 qiuosd /api/exec 真实命令执行 + QIU Safe 审计。"""

import os
import sys
import json
import urllib.request
import urllib.error

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import theme as T

BACKEND = os.environ.get("QIUOS_BACKEND", "http://127.0.0.1:8890")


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
            return {"ok": False, "stderr": "HTTP " + str(e.code)}
    except Exception as e:
        return {"ok": False, "stderr": str(e)}


def create_window(shell):
    win = Gtk.Window(title="终端 · QIUOS")
    win.set_default_size(760, 480)
    win.set_name("qiu-win")
    cfg = shell.cfg
    user = cfg.get("user", "qiu")
    host = cfg.get("hostname", "qiuos")
    sid = "shell-" + user

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.add(box)

    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    header.set_name("qiu-header")
    header.set_border_width(8)
    title = Gtk.Label(label="终端 · qiuosd 真实执行")
    title.set_name("qiu-title")
    title.set_xalign(0)
    header.pack_start(title, False, False, 0)
    led = Gtk.Label(label="● LIVE · QIU Safe ON")
    led.set_name("qiu-dim")
    header.pack_end(led, False, False, 0)
    box.pack_start(header, False, False, 0)

    view = Gtk.TextView()
    view.set_editable(False)
    view.set_name("qiu-win")
    view.modify_font(Pango.FontDescription("Noto Sans Mono 12"))
    view.modify_text(Gtk.StateFlags.NORMAL, Gdk.Color.parse(T.FG)[1])
    buf = view.get_buffer()
    buf.set_text("QIUOS 终端 · Linux 6.12 LTS\n输入命令，经 qiuosd 审计后真实执行。输入 help 查看帮助。\n")
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.add(view)
    box.pack_start(scroll, True, True, 0)

    entry_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    entry_box.set_border_width(8)
    prompt = Gtk.Label(label=f"{user}@{host}:~$")
    prompt.set_name("qiu-muted")
    prompt.modify_font(Pango.FontDescription("Noto Sans Mono 12"))
    entry = Gtk.Entry()
    entry.set_name("qiu-entry")
    entry.modify_font(Pango.FontDescription("Noto Sans Mono 12"))
    run = Gtk.Button(label="执行")
    run.set_name("qiu-btn")
    entry_box.pack_start(prompt, False, False, 0)
    entry_box.pack_start(entry, True, True, 0)
    entry_box.pack_start(run, False, False, 0)
    box.pack_start(entry_box, False, False, 0)

    history = []
    hist_idx = [0]

    def append(text):
        end = buf.get_end_iter()
        buf.insert(end, text)
        mark = buf.get_mark("end")
        if not mark:
            buf.create_mark("end", end, True)
        view.scroll_to_mark(buf.get_mark("end"), 0.0, False, 0, 0)

    def do_exec(cmd=None):
        command = cmd if cmd is not None else entry.get_text().strip()
        if not command:
            return
        history.append(command)
        hist_idx[0] = len(history)
        entry.set_text("")
        append(f"\n{prompt.get_text()} {command}\n")

        if command in ("clear",):
            buf.set_text("")
            return
        if command in ("help",):
            append("help    clear    pwd    ls    cd <dir>    echo <text>\n"
                   "任何 shell 命令均经 QIU Safe 审计后由 qiuosd 真实执行。\n")
            return
        if command == "exit":
            win.destroy()
            return

        # QIU Safe confirm 流程
        confirm_cmd = None
        if command.startswith("confirm "):
            confirm_cmd = command[len("confirm "):].strip()
            if not confirm_cmd:
                append("用法：confirm <命令>\n")
                return
            command = confirm_cmd

        run.set_sensitive(False)
        def worker():
            if confirm_cmd:
                result = api("/api/exec/confirm", {"command": confirm_cmd, "session": sid, "user": user})
            else:
                result = api("/api/exec", {"command": command, "session": sid, "user": user})
            GLib.idle_add(finish, result)
        import threading
        threading.Thread(target=worker, daemon=True).start()

    def finish(result):
        run.set_sensitive(True)
        if result.get("dryRun"):
            append("[演练] " + str(result.get("stdout", "")) + "\n")
            return
        out = result.get("stdout", "") or ""
        err = result.get("stderr", "") or ""
        if out:
            append(out if out.endswith("\n") else out + "\n")
        if err:
            append("[stderr] " + (err if err.endswith("\n") else err + "\n"))
        if result.get("safe") == "confirm" and not result.get("ok"):
            append("⚠ 该命令被 QIU Safe 标记需确认。执行 confirm <命令> 可继续。\n")

    def on_run(btn):
        do_exec()

    def on_key(widget, event):
        if event.keyval == Gdk.KEY_Return:
            do_exec()
            return True
        if event.keyval == Gdk.KEY_Up and history:
            hist_idx[0] = max(0, hist_idx[0] - 1)
            entry.set_text(history[hist_idx[0]])
            return True
        if event.keyval == Gdk.KEY_Down and history:
            hist_idx[0] = min(len(history), hist_idx[0] + 1)
            entry.set_text(history[hist_idx[0]] if hist_idx[0] < len(history) else "")
            return True
        return False

    run.connect("clicked", on_run)
    entry.connect("key-press-event", on_key)
    entry.grab_focus()
    return win
