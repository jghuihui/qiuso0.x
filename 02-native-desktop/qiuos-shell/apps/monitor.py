"""QIUOS 系统监视器 · 读取 /proc 实时显示 CPU / 内存 / 磁盘 / 网络。"""

import os

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

sys_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if sys_path not in __import__("sys").path:
    __import__("sys").path.insert(0, sys_path)
import theme as T


def _read(path, default=""):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except Exception:
        return default


def cpu_percent():
    a = _read("/proc/stat")
    b = _read("/proc/stat")
    if not a or not b:
        return 0.0
    def parse(s):
        vals = [int(x) for x in s.splitlines()[0].split()[1:8]]
        idle = vals[3] + vals[4]
        total = sum(vals)
        return idle, total
    try:
        i1, t1 = parse(a)
        i2, t2 = parse(b)
        dt = t2 - t1
        return max(0.0, min(100.0, (1 - (i2 - i1) / dt) * 100)) if dt else 0.0
    except Exception:
        return 0.0


def mem_info():
    info = {}
    for line in _read("/proc/meminfo").splitlines():
        parts = line.split(":")
        if len(parts) == 2:
            try:
                info[parts[0]] = int(parts[1].strip().split()[0])
            except Exception:
                pass
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", info.get("MemFree", 0))
    return total, avail


def net_bytes():
    rx = tx = 0
    for line in _read("/proc/net/dev").splitlines()[2:]:
        parts = line.split()
        if len(parts) >= 10:
            try:
                rx += int(parts[1])
                tx += int(parts[9])
            except Exception:
                pass
    return rx, tx


def create_window(shell):
    win = Gtk.Window(title="系统监视器 · QIUOS")
    win.set_default_size(620, 520)
    win.set_name("qiu-win")

    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(T.GLOBAL_CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:
        pass

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    root.set_border_width(16)
    win.add(root)

    title = Gtk.Label(label="系统监视器 · 实时")
    title.set_name("qiu-title")
    title.set_xalign(0)
    root.pack_start(title, False, False, 0)

    rows = {}
    for key, label in [("cpu", "CPU 使用率"), ("mem", "内存"),
                       ("disk", "根分区"), ("net", "网络 (RX / TX)"),
                       ("uptime", "运行时间"), ("host", "主机名 / 内核")]:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        name = Gtk.Label(label=label)
        name.set_name("qiu-muted")
        name.set_xalign(0)
        name.set_size_request(130, -1)
        val = Gtk.Label(label="—")
        val.set_xalign(0)
        val.set_name("qiu-win")
        box.pack_start(name, False, False, 0)
        box.pack_start(val, True, True, 0)
        root.pack_start(box, False, False, 0)
        rows[key] = val

    cpu_bar = Gtk.ProgressBar()
    mem_bar = Gtk.ProgressBar()
    for bar in (cpu_bar, mem_bar):
        root.pack_start(bar, False, False, 0)

    state = {"last_net": None}

    def update():
        rows["cpu"].set_text("%.1f %%" % cpu_percent())
        cpu_bar.set_fraction(cpu_percent() / 100.0)
        total, avail = mem_info()
        used = total - avail
        pct = used / total if total else 0
        rows["mem"].set_text("%.1f / %.1f GiB（%.0f%%）" %
                             (used / 1048576, total / 1048576, pct * 100))
        mem_bar.set_fraction(pct)

        try:
            st = os.statvfs("/")
            cap = st.f_blocks * st.f_frsize
            free = st.f_bavail * st.f_frsize
            rows["disk"].set_text("%.1f / %.1f GiB 可用" %
                                  (free / 1073741824, cap / 1073741824))
        except Exception:
            rows["disk"].set_text("—")

        rx, tx = net_bytes()
        if state["last_net"]:
            prx, ptx, t = state["last_net"]
            import time
            dt = max(0.001, time.time() - t)
            rows["net"].set_text("%.1f KB/s  /  %.1f KB/s" %
                                 ((rx - prx) / dt / 1024, (tx - ptx) / dt / 1024))
        else:
            rows["net"].set_text("%.1f MiB / %.1f MiB 累计" %
                                 (rx / 1048576, tx / 1048576))
        import time
        state["last_net"] = (rx, tx, time.time())

        try:
            up = float(_read("/proc/uptime").split()[0])
            rows["uptime"].set_text("%d 天 %d 小时 %d 分" %
                                    (int(up // 86400), int(up % 86400 // 3600),
                                     int(up % 3600 // 60)))
        except Exception:
            rows["uptime"].set_text("—")

        rows["host"].set_text(_read("/etc/hostname") + " · " + os.uname().release)
        return True

    update()
    GLib.timeout_add(1000, update)
    return win
