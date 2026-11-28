"""QIUOS 安装程序 · 原生 GTK3

流程：欢迎 → 磁盘 → 账户 → 确认 → 安装 → 完成
底层调用 /usr/local/bin/qiu-install 执行真实的分区、格式化、系统拷贝、
GRUB（BIOS + UEFI）安装、用户/主机名/时区配置。
"""
import os
import re
import sys
import json
import time
import shutil
import subprocess
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import theme as T

CLI = "/usr/local/bin/qiu-install"
STEPS = ["欢迎", "磁盘", "账户", "确认", "安装", "完成"]
TIMEZONES = [
    ("Asia/Shanghai", "中国标准时间 · 上海"),
    ("Asia/Hong_Kong", "香港时间"),
    ("Asia/Taipei", "台北时间"),
    ("Asia/Tokyo", "日本标准时间 · 东京"),
    ("UTC", "协调世界时 UTC"),
    ("Europe/London", "英国时间 · 伦敦"),
    ("America/New_York", "美国东部时间 · 纽约"),
]
PHASES = {
    "partition": (0.05, "正在创建 GPT 分区表…"),
    "format": (0.12, "正在格式化 EFI 与根分区…"),
    "copy": (0.20, "正在复制系统文件（可能需要几分钟）…"),
    "config": (0.84, "正在写入用户、主机名与时区…"),
    "boot": (0.92, "正在安装 GRUB 引导程序…"),
    "done": (1.00, "安装完成"),
}

CSS = """
#qiu-win { background-color: #0D1219; }
#qiu-ins-side { background-color: #05070B; border-right: 1px solid rgba(255,255,255,0.07); }
#qiu-ins-brand { font-size: 18px; font-weight: 600; color: #E8EEF7; }
#qiu-ins-tiny { font-size: 11px; color: #7E8B9E; }
#qiu-ins-step { font-size: 12px; color: #6E7B8F; padding: 7px 0; }
#qiu-ins-step.active { color: #E8EEF7; font-weight: 600; }
#qiu-ins-step.done { color: #8FB8A8; }
#qiu-ins-h1 { font-size: 26px; font-weight: 600; color: #E8EEF7; }
#qiu-ins-h2 { font-size: 15px; font-weight: 600; color: #E8EEF7; }
#qiu-ins-dim { font-size: 12px; color: #8794A8; }
#qiu-ins-error { font-size: 12px; color: #E0A98F; }
#qiu-ins-warn { background-color: rgba(224,169,143,0.08); border: 1px solid rgba(224,169,143,0.24);
                border-radius: 10px; padding: 12px; color: #E0A98F; font-size: 12px; }
#qiu-ins-card { background-color: rgba(255,255,255,0.035); border: 1px solid rgba(255,255,255,0.075);
                border-radius: 12px; padding: 16px; }
#qiu-ins-disk { background-color: rgba(255,255,255,0.025); border: 1px solid rgba(255,255,255,0.07);
                border-radius: 10px; padding: 10px 12px; }
#qiu-ins-disk.selected { border-color: rgba(127,182,245,0.60); background-color: rgba(127,182,245,0.07); }
#qiu-ins-disk-title { font-size: 13px; font-weight: 600; }
#qiu-ins-badge { font-size: 10.5px; color: #E0A98F; }
#qiu-ins-btn { background-color: #7FB6F5; color: #051019; font-weight: 600;
               border-radius: 8px; padding: 8px 22px; border: none; }
#qiu-ins-ghost { background-color: transparent; color: #C3CEDD;
                 border: 1px solid rgba(255,255,255,0.14); border-radius: 8px; padding: 8px 18px; }
#qiu-ins-nav { background-color: #05070B; border-top: 1px solid rgba(255,255,255,0.075); }
#qiu-ins-log { font-family: "Noto Sans Mono", "DejaVu Sans Mono", monospace;
               font-size: 11px; color: #A9B8CC; background-color: #04060A; padding: 10px; }
#qiu-ins-ok { font-size: 24px; font-weight: 600; color: #8FB8A8; }
"""


def run_cli(args, timeout=20):
    try:
        r = subprocess.run([CLI] + args, capture_output=True, text=True, timeout=timeout)
        return r
    except Exception as e:
        return None


def list_disks():
    """返回 (磁盘列表, 错误信息)，错误信息用于在界面上说明检测失败原因。"""
    r = run_cli(["--list-disks", "--json"])
    if r is None:
        return [], f"无法执行 {CLI}"
    if r.returncode != 0:
        return [], ((r.stderr or r.stdout or "").strip()
                    or f"qiu-install 退出码 {r.returncode}")[-300:]
    try:
        data = json.loads(r.stdout.strip() or "{}")
    except Exception:
        return [], ("磁盘信息解析失败：" + (r.stdout or "").strip())[-300:]
    if not data.get("ok"):
        return [], str(data.get("error") or "未知错误")
    return data.get("disks", []), ""


def size_gb(text):
    m = re.match(r"\s*([\d.]+)\s*([KMGTP]?)", str(text or "").upper())
    if not m:
        return 0.0
    v = float(m.group(1))
    u = m.group(2)
    return {"": v / (1024 ** 3), "K": v / (1024 ** 2), "M": v / 1024,
            "G": v, "T": v * 1024, "P": v * 1024 ** 2}[u]


def disk_base(dev):
    name = os.path.basename(dev or "")
    if re.match(r"^(sd|vd|hd)[a-z]+", name):
        return re.match(r"^([a-z]+)", name).group(1)
    if name.startswith(("nvme", "mmcblk")):
        return re.sub(r"p\d+$", "", name)
    return re.sub(r"\d+$", "", name)


def live_disks():
    """找出承载当前 Live 介质的磁盘，禁止作为安装目标。"""
    out = set()
    try:
        with open("/proc/mounts", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) < 3 or not parts[0].startswith("/dev/"):
                    continue
                src, mp, fs = parts[0], parts[1], parts[2]
                if fs == "iso9660" or mp in ("/mnt", "/run/qiuos/media"):
                    base = disk_base(src)
                    if base:
                        out.add("/dev/" + base)
    except Exception:
        pass
    return out


def firmware_mode():
    return "UEFI" if os.path.isdir("/sys/firmware/efi") else "Legacy BIOS"


def is_nvme(device):
    return os.path.basename(device or "").startswith("nvme")


class Installer:
    def __init__(self, shell):
        self.shell = shell
        self.index = 0
        self.selected_disk = None
        self.disk_rows = []
        self.installing = False
        self.installed = False
        self.failed = False
        self.proc = None
        self._pulse_id = None

        self.win = Gtk.Window(title="安装 QIUOS")
        self.win.set_name("qiu-win")
        self.win.set_default_size(980, 660)
        self.win.set_position(Gtk.WindowPosition.CENTER)
        self.win.set_keep_above(True)
        self._apply_geometry()
        self.win.connect("delete-event", self._on_delete)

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
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        side.set_name("qiu-ins-side")
        side.set_size_request(210, -1)
        side.set_border_width(26)
        logo = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("install", T.BLUE, 36))
        logo.set_halign(Gtk.Align.START)
        side.pack_start(logo, False, False, 0)
        brand = Gtk.Label(label="QIUOS")
        brand.set_xalign(0)
        brand.set_name("qiu-ins-brand")
        side.pack_start(brand, False, False, 0)
        sub = Gtk.Label(label="安装程序")
        sub.set_xalign(0)
        sub.set_name("qiu-ins-tiny")
        side.pack_start(sub, False, False, 0)
        side.pack_start(Gtk.Separator(), False, False, 8)
        self.step_labels = []
        for name in STEPS:
            l = Gtk.Label(label=name)
            l.set_xalign(0)
            l.set_name("qiu-ins-step")
            side.pack_start(l, False, False, 0)
            self.step_labels.append(l)
        root.pack_start(side, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.pack_start(right, True, True, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
        self.stack.set_border_width(34)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.stack)
        right.pack_start(scroll, True, True, 0)

        self.pages = [
            self._page_welcome(),
            self._page_disk(),
            self._page_account(),
            self._page_confirm(),
            self._page_install(),
            self._page_done(),
        ]
        for i, p in enumerate(self.pages):
            self.stack.add_named(p, f"p{i}")

        # 底部导航
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        nav.set_name("qiu-ins-nav")
        nav.set_border_width(16)
        nav.set_margin_end(24)
        self.hint = Gtk.Label(label="")
        self.hint.set_xalign(0)
        self.hint.set_name("qiu-ins-tiny")
        nav.pack_start(self.hint, True, True, 0)
        self.btn_back = Gtk.Button(label="上一步")
        self.btn_back.set_name("qiu-ins-ghost")
        self.btn_next = Gtk.Button(label="继续")
        self.btn_next.set_name("qiu-ins-btn")
        self.btn_back.connect("clicked", lambda _b: self._back())
        self.btn_next.connect("clicked", lambda _b: self._next())
        nav.pack_start(self.btn_back, False, False, 0)
        nav.pack_start(self.btn_next, False, False, 0)
        right.pack_start(nav, False, False, 0)

        self._set_page(0)
        GLib.timeout_add(300, self._after_show)

    def _apply_geometry(self):
        """在窗口显示前确定尺寸，避免显示后再 resize 留下重绘残影。"""
        try:
            s = Gdk.Screen.get_default()
            w, h = s.get_width(), s.get_height()
            ww = min(1180, max(700, w - 40))
            hh = min(780, max(480, h - 140))
            self.win.resize(ww, hh)
            self.win.move(max(0, (w - ww) // 2), max(0, min(24, (h - hh) // 2)))
        except Exception:
            pass

    def _after_show(self):
        # win.show_all() 会无视单个控件的 set_visible(False)，这里重新应用导航状态
        self._update_nav()
        self.win.queue_draw()
        self.log_view.queue_draw()
        if self.log_scroll:
            self.log_scroll.queue_draw()
        return False

    # ---------- 页面 ----------
    def _page_welcome(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_spacing(14)
        icon = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("install", T.BLUE, 64))
        icon.set_halign(Gtk.Align.START)
        box.pack_start(icon, False, False, 0)
        h = Gtk.Label(label="欢迎使用 QIUOS")
        h.set_xalign(0)
        h.set_name("qiu-ins-h1")
        box.pack_start(h, False, False, 0)
        p = Gtk.Label(label="安装程序会把 QIUOS 安装到本地磁盘，写入 EFI 与根分区，\n"
                            "安装 GRUB 引导，并创建你的用户账户。")
        p.set_xalign(0)
        p.set_name("qiu-ins-dim")
        box.pack_start(p, False, False, 0)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_name("qiu-ins-card")
        for text in [
            "• 自动分区：512 MiB EFI（FAT32）+ 剩余空间根分区（ext4）",
            "• 同时写入 BIOS（i386-pc）与 UEFI（x86_64-efi）引导",
            "• 安装完成后可持久保存系统设置与用户文件",
        ]:
            l = Gtk.Label(label=text)
            l.set_xalign(0)
            l.set_name("qiu-ins-dim")
            card.pack_start(l, False, False, 0)
        box.pack_start(card, False, False, 6)

        warn = Gtk.Label(label="注意：安装会清除目标磁盘上的全部分区与数据，且无法撤销。")
        warn.set_xalign(0)
        warn.set_line_wrap(True)
        warn.set_name("qiu-ins-warn")
        box.pack_start(warn, False, False, 0)
        return box

    def _page_disk(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        h = Gtk.Label(label="选择安装磁盘")
        h.set_xalign(0)
        h.set_name("qiu-ins-h1")
        head.pack_start(h, False, False, 0)
        btn = Gtk.Button(label="刷新")
        btn.set_name("qiu-ins-ghost")
        btn.connect("clicked", lambda _b: self._refresh_disks())
        head.pack_end(btn, False, False, 0)
        box.pack_start(head, False, False, 0)
        sub = Gtk.Label(label="整个磁盘将被重新分区。当前启动盘不可选。")
        sub.set_xalign(0)
        sub.set_name("qiu-ins-dim")
        box.pack_start(sub, False, False, 0)

        self.disk_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(self.disk_box, False, False, 0)
        self.disk_error = Gtk.Label(label="")
        self.disk_error.set_xalign(0)
        self.disk_error.set_line_wrap(True)
        self.disk_error.set_name("qiu-ins-error")
        box.pack_start(self.disk_error, False, False, 0)
        self.disk_hint = Gtk.Label(label="")
        self.disk_hint.set_xalign(0)
        self.disk_hint.set_line_wrap(True)
        self.disk_hint.set_name("qiu-ins-error")
        box.pack_start(self.disk_hint, False, False, 0)
        return box

    def _page_account(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        h = Gtk.Label(label="创建你的账户")
        h.set_xalign(0)
        h.set_name("qiu-ins-h1")
        box.pack_start(h, False, False, 0)
        sub = Gtk.Label(label="安装完成后首次启动会直接进入桌面，不再运行初始设置。")
        sub.set_xalign(0)
        sub.set_name("qiu-ins-dim")
        box.pack_start(sub, False, False, 0)

        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        self.ent_user = Gtk.Entry()
        self.ent_user.set_text("qiu")
        self.ent_full = Gtk.Entry()
        self.ent_full.set_text("QIU 用户")
        self.ent_host = Gtk.Entry()
        self.ent_host.set_text("qiuos")
        self.ent_pwd = Gtk.Entry()
        self.ent_pwd.set_visibility(False)
        self.ent_pwd.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.ent_pwd2 = Gtk.Entry()
        self.ent_pwd2.set_visibility(False)
        self.ent_pwd2.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.cmb_tz = Gtk.ComboBoxText()
        for tz, label in TIMEZONES:
            self.cmb_tz.append(tz, label)
        self.cmb_tz.set_active(0)

        rows = [
            ("用户名", self.ent_user, "用于登录与 /home 目录，只能小写字母/数字/下划线"),
            ("全名", self.ent_full, "显示在登录界面与桌面顶栏"),
            ("计算机名", self.ent_host, "网络中的主机名"),
            ("密码", self.ent_pwd, "至少 6 个字符"),
            ("确认密码", self.ent_pwd2, ""),
            ("时区", self.cmb_tz, ""),
        ]
        for i, (label, widget, tip) in enumerate(rows):
            l = Gtk.Label(label=label)
            l.set_xalign(0)
            l.set_size_request(82, -1)
            l.set_name("qiu-ins-dim")
            grid.attach(l, 0, i, 1, 1)
            widget.set_hexpand(True)
            grid.attach(widget, 1, i, 1, 1)
            if tip:
                t = Gtk.Label(label=tip)
                t.set_xalign(0)
                t.set_name("qiu-ins-tiny")
                grid.attach(t, 1, i + 6, 1, 1)
        box.pack_start(grid, False, False, 0)

        self.account_error = Gtk.Label(label="")
        self.account_error.set_xalign(0)
        self.account_error.set_name("qiu-ins-error")
        box.pack_start(self.account_error, False, False, 0)
        return box

    def _page_confirm(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        h = Gtk.Label(label="确认安装")
        h.set_xalign(0)
        h.set_name("qiu-ins-h1")
        box.pack_start(h, False, False, 0)
        sub = Gtk.Label(label="请核对以下信息。点击「开始安装」后立即写入磁盘。")
        sub.set_xalign(0)
        sub.set_name("qiu-ins-dim")
        box.pack_start(sub, False, False, 0)
        self.summary_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.summary_box.set_name("qiu-ins-card")
        box.pack_start(self.summary_box, False, False, 0)
        warn = Gtk.Label(label="目标磁盘上的所有分区与数据都会被清除，包括其他操作系统。")
        warn.set_xalign(0)
        warn.set_line_wrap(True)
        warn.set_name("qiu-ins-warn")
        box.pack_start(warn, False, False, 0)
        return box

    def _page_install(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        h = Gtk.Label(label="正在安装 QIUOS")
        h.set_xalign(0)
        h.set_name("qiu-ins-h1")
        box.pack_start(h, False, False, 0)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.spinner = Gtk.Spinner()
        row.pack_start(self.spinner, False, False, 0)
        self.phase_label = Gtk.Label(label="准备中…")
        self.phase_label.set_xalign(0)
        self.phase_label.set_name("qiu-ins-h2")
        row.pack_start(self.phase_label, False, False, 0)
        box.pack_start(row, False, False, 0)
        self.progress = Gtk.ProgressBar()
        self.progress.set_pulse_step(0.08)
        box.pack_start(self.progress, False, False, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_size_request(-1, 280)
        self.log_scroll = sw
        self.log_lines = []
        self.log_view = Gtk.Label(label="")
        self.log_view.set_name("qiu-ins-log")
        self.log_view.set_xalign(0)
        self.log_view.set_yalign(0)
        self.log_view.set_line_wrap(True)
        self.log_view.set_selectable(True)
        sw.add(self.log_view)
        box.pack_start(sw, True, True, 0)

        self.install_error = Gtk.Label(label="")
        self.install_error.set_xalign(0)
        self.install_error.set_line_wrap(True)
        self.install_error.set_name("qiu-ins-error")
        box.pack_start(self.install_error, False, False, 0)
        return box

    def _page_done(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_valign(Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_pixbuf(T.icon_pixbuf("check", "#8FB8A8", 56))
        icon.set_halign(Gtk.Align.START)
        box.pack_start(icon, False, False, 0)
        self.done_title = Gtk.Label(label="安装完成")
        self.done_title.set_xalign(0)
        self.done_title.set_name("qiu-ins-ok")
        box.pack_start(self.done_title, False, False, 0)
        self.done_text = Gtk.Label(label="")
        self.done_text.set_xalign(0)
        self.done_text.set_line_wrap(True)
        self.done_text.set_name("qiu-ins-dim")
        box.pack_start(self.done_text, False, False, 0)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_name("qiu-ins-card")
        self.done_summary = Gtk.Label(label="")
        self.done_summary.set_xalign(0)
        self.done_summary.set_line_wrap(True)
        self.done_summary.set_name("qiu-ins-dim")
        card.pack_start(self.done_summary, False, False, 0)
        box.pack_start(card, False, False, 0)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        close = Gtk.Button(label="关闭安装程序")
        close.set_name("qiu-ins-ghost")
        close.connect("clicked", lambda _b: self.win.destroy())
        poweroff = Gtk.Button(label="关机")
        poweroff.set_name("qiu-ins-ghost")
        poweroff.connect("clicked", lambda _b: subprocess.Popen(["systemctl", "poweroff"]))
        buttons.pack_start(close, False, False, 0)
        buttons.pack_start(poweroff, False, False, 0)
        box.pack_start(buttons, False, False, 0)
        return box

    # ---------- 数据 ----------
    def _refresh_disks(self):
        for child in self.disk_box.get_children():
            self.disk_box.remove(child)
        self.disk_rows = []
        self.selected_disk = None
        self.disk_hint.set_text("")
        live = live_disks()
        disks, err = list_disks()
        group = None
        first = None
        for d in disks:
            dev = d.get("device", "")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.set_name("qiu-ins-disk")
            radio = Gtk.RadioButton.new_with_label_from_widget(group, "")
            group = group or radio
            is_live = dev in live
            small = size_gb(d.get("size")) < 8
            radio.set_sensitive(not is_live and not small)
            radio.connect("toggled", self._on_disk_toggled, d, row, radio)
            row.pack_start(radio, False, False, 0)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title = Gtk.Label(label=f"{dev}    {d.get('size','?')}")
            title.set_xalign(0)
            title.set_name("qiu-ins-disk-title")
            text.pack_start(title, False, False, 0)
            meta = " ".join(x for x in [d.get("model", ""), d.get("tran", "")] if x)
            m = Gtk.Label(label=meta or "本地磁盘")
            m.set_xalign(0)
            m.set_name("qiu-ins-tiny")
            text.pack_start(m, False, False, 0)
            row.pack_start(text, True, True, 0)
            if is_live:
                b = Gtk.Label(label="当前启动盘")
                b.set_name("qiu-ins-badge")
                row.pack_end(b, False, False, 0)
            elif small:
                b = Gtk.Label(label="空间不足 8GB")
                b.set_name("qiu-ins-badge")
                row.pack_end(b, False, False, 0)
            self.disk_box.pack_start(row, False, False, 0)
            self.disk_rows.append((row, radio, d, is_live or small))
            if not is_live and not small and first is None:
                first = radio
        # 这些行是在窗口 show_all 之后动态添加的，必须显式 show_all 才会显示
        self.disk_box.show_all()
        if first is not None:
            first.set_active(True)
            # 第一个 Radio 创建时默认就是激活态，set_active(True) 不会触发 toggled，
            # 这里补一次选中处理，否则 selected_disk 一直是 None。
            if self.selected_disk is None:
                for row, radio, d, disabled in self.disk_rows:
                    if radio is first:
                        self._on_disk_toggled(radio, d, row, radio)
                        break
        if err:
            self.disk_error.set_text("检测磁盘失败：" + err)
        elif first is None:
            self.disk_error.set_text(
                "未检测到可安装磁盘（需要 ≥ 8GB，且不能是当前启动盘）。\n"
                "若为虚拟机：请把磁盘控制器改为 SATA/AHCI 或 NVMe，再点「刷新」。")
        else:
            self.disk_error.set_text("")
        self._update_nav()

    def _on_disk_toggled(self, radio, disk, row, _r):
        if not radio.get_active():
            return
        self.selected_disk = disk
        dev = disk.get("device", "")
        if is_nvme(dev) and firmware_mode() == "Legacy BIOS":
            self.disk_hint.set_text(
                "当前固件是 Legacy BIOS，VMware 无法从 NVMe 磁盘启动。"
                "请改用 UEFI 固件，或选择 SATA/SCSI 磁盘安装。")
        else:
            self.disk_hint.set_text("")
        for r, _rad, _d, disabled in self.disk_rows:
            ctx = r.get_style_context()
            if r is row and not disabled:
                ctx.add_class("selected")
            else:
                ctx.remove_class("selected")
        self._update_nav()

    def _update_summary(self):
        for child in self.summary_box.get_children():
            self.summary_box.remove(child)
        d = self.selected_disk or {}
        rows = [
            ("目标磁盘", f"{d.get('device','?')}    {d.get('size','?')}    {d.get('model','')}".strip()),
            ("分区方案", "GPT · EFI 512 MiB (FAT32) + 根分区 剩余空间 (ext4)"),
            ("固件", firmware_mode()),
            ("引导方式", "BIOS (i386-pc) + UEFI (x86_64-efi) · GRUB"),
            ("用户名", self.ent_user.get_text().strip()),
            ("全名", self.ent_full.get_text().strip()),
            ("计算机名", self.ent_host.get_text().strip()),
            ("时区", self.cmb_tz.get_active_id() or "Asia/Shanghai"),
        ]
        for k, v in rows:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            kl = Gtk.Label(label=k)
            kl.set_xalign(0)
            kl.set_size_request(88, -1)
            kl.set_name("qiu-ins-dim")
            vl = Gtk.Label(label=v)
            vl.set_xalign(0)
            vl.set_selectable(True)
            r.pack_start(kl, False, False, 0)
            r.pack_start(vl, True, True, 0)
            self.summary_box.pack_start(r, False, False, 0)
        self.summary_box.show_all()

    # ---------- 导航 ----------
    def _set_page(self, index):
        self.index = index
        self.stack.set_visible_child_name(f"p{index}")
        for i, label in enumerate(self.step_labels):
            ctx = label.get_style_context()
            ctx.remove_class("active")
            ctx.remove_class("done")
            if i < index:
                ctx.add_class("done")
            elif i == index:
                ctx.add_class("active")
        self._update_nav()

    def _update_nav(self):
        i = self.index
        self.btn_back.set_visible(i in (1, 2, 3) and not self.installing)
        self.btn_next.set_visible(True)
        self.btn_next.set_sensitive(True)
        self.btn_next.set_label("继续")
        self.hint.set_text("")
        if i == 0:
            pass
        elif i == 1:
            if self.selected_disk is None:
                self.btn_next.set_sensitive(False)
                self.hint.set_text("请选择一个磁盘")
        elif i == 2:
            pass
        elif i == 3:
            self.btn_next.set_label("开始安装")
        elif i == 4:
            if self.installing:
                self.btn_next.set_label("安装中…")
                self.btn_next.set_sensitive(False)
                self.btn_back.set_visible(False)
            elif self.failed:
                self.btn_next.set_label("返回修改")
                self.btn_back.set_visible(False)
            else:
                self.btn_next.set_label("安装中…")
                self.btn_next.set_sensitive(False)
                self.btn_back.set_visible(False)
        elif i == 5:
            self.btn_back.set_visible(False)
            self.btn_next.set_label("立即重启")

    def _back(self):
        if self.installing:
            return
        if self.index in (1, 2, 3):
            self._set_page(self.index - 1)

    def _next(self):
        if self.installing:
            return
        i = self.index
        if i == 0:
            self._set_page(1)
            self._refresh_disks()
        elif i == 1:
            if self.selected_disk is None:
                self.disk_error.set_text("请先选择一个磁盘")
                return
            self._set_page(2)
        elif i == 2:
            if self._validate_account():
                self._set_page(3)
                self._update_summary()
        elif i == 3:
            self._set_page(4)
            self._start_install()
        elif i == 4:
            if self.failed:
                self.failed = False
                self._set_page(3)
                self._update_summary()
        elif i == 5:
            self._reboot()

    def _validate_account(self):
        user = self.ent_user.get_text().strip()
        host = self.ent_host.get_text().strip()
        pwd = self.ent_pwd.get_text()
        pwd2 = self.ent_pwd2.get_text()
        if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user) or user == "root":
            self.account_error.set_text("用户名不合法：小写字母/数字/下划线，不能以数字开头，且不能是 root")
            return False
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,62}", host):
            self.account_error.set_text("计算机名不合法：字母/数字/点/短横线，不能以符号开头")
            return False
        if len(pwd) < 6:
            self.account_error.set_text("密码至少 6 个字符")
            return False
        if pwd != pwd2:
            self.account_error.set_text("两次输入的密码不一致")
            return False
        self.account_error.set_text("")
        return True

    # ---------- 安装 ----------
    def _start_install(self):
        if self.installing or self.selected_disk is None:
            return
        self.installing = True
        self.installed = False
        self.failed = False
        self.install_error.set_text("")
        self.phase_label.set_text("准备安装…")
        self.progress.set_fraction(0.0)
        self.log_lines = []
        self.log_view.set_text("")
        self.spinner.start()
        self._append_log(f"目标磁盘: {self.selected_disk.get('device')}  {self.selected_disk.get('size')}")
        self._append_log(f"用户: {self.ent_user.get_text().strip()}  主机名: {self.ent_host.get_text().strip()}")
        self._append_log("")
        self._pulse_id = GLib.timeout_add(120, self._pulse)
        self._update_nav()

        env = os.environ.copy()
        env["QIU_INSTALL_PASSWORD"] = self.ent_pwd.get_text()
        cmd = [
            CLI, "--disk", self.selected_disk["device"], "--mode", "install", "--yes",
            "--user", self.ent_user.get_text().strip(),
            "--fullname", self.ent_full.get_text().strip(),
            "--hostname", self.ent_host.get_text().strip(),
            "--timezone", self.cmb_tz.get_active_id() or "Asia/Shanghai",
        ]
        try:
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, env=env)
        except Exception as e:
            self._on_done(1, f"无法启动安装器: {e}")
            return
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()

    def _pulse(self):
        if self.installing:
            self.progress.pulse()
            return True
        return False

    def _reader(self, proc):
        try:
            for line in proc.stdout:
                GLib.idle_add(self._on_line, line.rstrip("\n"))
        except Exception as e:
            GLib.idle_add(self._append_log, f"读取安装日志失败: {e}")
        rc = proc.wait()
        GLib.idle_add(self._on_done, rc, "")

    def _on_line(self, line):
        text = line.strip()
        if not text:
            return
        if text.startswith("[qiu-install] PHASE:"):
            phase = text.split("PHASE:", 1)[1].strip()
            frac, label = PHASES.get(phase, (None, None))
            if label:
                self.phase_label.set_text(label)
            if frac is not None:
                self.progress.set_fraction(frac)
            return
        self._append_log(text)

    def _append_log(self, text):
        self.log_lines.append(text)
        # 只保留最近 300 行，避免日志过长拖慢整体重绘
        if len(self.log_lines) > 300:
            self.log_lines = self.log_lines[-300:]
        self.log_view.set_text("\n".join(self.log_lines))
        # 整体 set_text + queue_draw，避免 TextView 增量插入在 Xorg 下残留旧像素
        self.log_view.queue_draw()
        adj = self.log_scroll.get_vadjustment()
        if adj:
            adj.set_value(adj.get_upper() - adj.get_page_size())
        self.log_scroll.queue_draw()

    def _on_done(self, rc, message=""):
        self.installing = False
        if self._pulse_id:
            GLib.source_remove(self._pulse_id)
            self._pulse_id = None
        self.spinner.stop()
        if rc == 0:
            self.installed = True
            self.progress.set_fraction(1.0)
            self.phase_label.set_text("安装完成")
            self._append_log("[完成] qiu-install 退出码 0")
            self._set_page(5)
            d = self.selected_disk or {}
            self.done_text.set_text(
                f"QIUOS 已安装到 {d.get('device','')}。\n"
                "重启前请先断开安装介质：虚拟机设置 → CD/DVD → 取消「启动时连接」。\n"
                "否则计算机会再次进入安装介质而不是新系统。")
            self.done_summary.set_text(
                f"用户：{self.ent_user.get_text().strip()}\n"
                f"主机名：{self.ent_host.get_text().strip()}\n"
                f"时区：{self.cmb_tz.get_active_id() or 'Asia/Shanghai'}\n"
                f"引导：BIOS + UEFI")
        else:
            self.failed = True
            self.phase_label.set_text("安装失败")
            msg = message or "安装未完成，请查看下方日志。"
            self.install_error.set_text(msg)
            self._append_log("")
            self._append_log(msg)
            self._update_nav()

    def _reboot(self):
        try:
            subprocess.Popen(["systemctl", "reboot"])
        except Exception as e:
            self.install_error.set_text(f"重启失败：{e}")

    def _on_delete(self, *_args):
        if self.installing:
            dlg = Gtk.MessageDialog(
                transient_for=self.win, flags=0, message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.OK, text="安装正在进行，不能关闭安装程序。")
            dlg.run()
            dlg.destroy()
            return True
        return False


def create_window(shell):
    ins = Installer(shell)
    return ins.win


def main():
    """Live 介质直接运行安装程序（qiuos-session.sh 调用）。"""
    win = Installer(None).win
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
