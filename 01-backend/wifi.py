"""QIUOS 无线网络后端（真实 iw / wpa_supplicant / udhcpc）。

不安装 NetworkManager：直接用内核 cfg80211 + wpa_supplicant + busybox udhcpc。
"""
import os
import re
import subprocess
import time
from pathlib import Path

CONF_DIR = Path("/etc/wpa_supplicant")
RUN_DIR = Path("/run/wpa_supplicant")
WPA_CONF = CONF_DIR / "qiuos.conf"


def _run(cmd, timeout=15):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def interfaces():
    """列出无线接口。"""
    out = []
    net = Path("/sys/class/net")
    if not net.is_dir():
        return out
    for d in sorted(net.iterdir()):
        if (d / "wireless").exists() or (d / "phy80211").exists():
            out.append(d.name)
    return out


def _iface_state(iface):
    try:
        return (Path("/sys/class/net") / iface / "operstate").read_text().strip()
    except Exception:
        return "unknown"


def scan(iface=None, rescan=True):
    """扫描周边热点。"""
    iface = iface or (interfaces() or [""])[0]
    if not iface:
        return {"ok": False, "error": "没有无线接口", "networks": []}
    _run(["ip", "link", "set", iface, "up"], 8)
    if _has_rfkill():
        _run(["rfkill", "unblock", "wifi"], 5)
    if rescan:
        _run(["iw", "dev", iface, "scan", "trigger"], 8)
        time.sleep(1.2)
    rc, out = _run(["iw", "dev", iface, "scan"], 20)
    if rc != 0:
        # 可能因 rfkill 或驱动未就绪
        return {"ok": False, "error": out.strip()[:300], "interface": iface, "networks": []}
    nets = []
    cur = {}
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("BSS "):
            if cur.get("ssid"):
                nets.append(cur)
            cur = {"bssid": s.split()[1].split("(")[0]}
        elif s.startswith("signal:"):
            try:
                cur["signal"] = int(float(s.split()[1].split()[0]))
            except Exception:
                cur["signal"] = -100
        elif s.startswith("SSID:"):
            cur["ssid"] = s[5:].strip()
        elif "RSN:" in s:
            cur["secure"] = True
        elif "WPA:" in s:
            cur["secure"] = True
    if cur.get("ssid"):
        nets.append(cur)
    # 去重，强信号优先
    seen = {}
    for n in nets:
        k = n["ssid"]
        if k not in seen or n.get("signal", -100) > seen[k].get("signal", -100):
            seen[k] = n
    result = sorted(seen.values(), key=lambda x: -x.get("signal", -100))
    for n in result:
        n.setdefault("secure", False)
        n["signalLabel"] = _signal_label(n.get("signal", -100))
    return {"ok": True, "interface": iface, "networks": result}


def _signal_label(sig):
    if sig >= -50:
        return "极佳"
    if sig >= -60:
        return "良好"
    if sig >= -70:
        return "一般"
    if sig >= -80:
        return "较弱"
    return "很差"


def _has_rfkill():
    return os.path.exists("/usr/sbin/rfkill") or os.path.exists("/usr/bin/rfkill")


def connect(iface, ssid, psk="", hidden=False):
    """连接热点：写配置 → wpa_supplicant → DHCP。"""
    if not iface or not ssid:
        return {"ok": False, "error": "缺少接口或 SSID"}
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    if psk:
        rc, out = _run(["wpa_passphrase", ssid, psk], 8)
        if rc != 0:
            netblock = f'network={{\n\tssid="{ssid}"\n\tpsk="{psk}"\n}}\n'
        else:
            # 去掉明文 psk 行，保留 #psk 注释与加密后的 psk
            lines = [l for l in out.splitlines() if not re.match(r"\s*psk=", l)]
            netblock = "\n".join(lines) + "\n"
    else:
        netblock = f'network={{\n\tssid="{ssid}"\n\tkey_mgmt=NONE\n}}\n'
    conf = ("ctrl_interface=/run/wpa_supplicant\n"
            "update_config=1\n\n" + netblock)
    WPA_CONF.write_text(conf)
    os.chmod(WPA_CONF, 0o600)
    _run(["ip", "link", "set", iface, "up"], 8)
    _run(["pkill", "-f", f"wpa_supplicant.*{iface}"], 5)
    time.sleep(0.4)
    rc, out = _run(["wpa_supplicant", "-B", "-i", iface, "-c", str(WPA_CONF)], 20)
    if rc != 0:
        return {"ok": False, "error": out.strip()[:300]}
    # 等关联
    for _ in range(20):
        rc2, link = _run(["iw", "dev", iface, "link"], 6)
        if "Connected to" in link:
            break
        time.sleep(0.6)
    else:
        return {"ok": False, "error": "关联超时（密码错误或信号不足）"}
    # 取地址
    _run(["ip", "addr", "flush", "dev", iface], 6)
    rc3, out3 = _run(["busybox", "udhcpc", "-i", iface, "-n", "-q", "-t", "6"], 25)
    ip = _ip_of(iface)
    return {"ok": bool(ip), "interface": iface, "ssid": ssid, "ip": ip,
            "dhcp": out3.strip()[-200:]}


def _ip_of(iface):
    rc, out = _run(["ip", "-4", "addr", "show", iface], 6)
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m else ""


def status(iface=None):
    iface = iface or (interfaces() or [""])[0]
    if not iface:
        return {"ok": False, "connected": False, "error": "没有无线接口"}
    rc, out = _run(["iw", "dev", iface, "link"], 6)
    ssid = ""
    m = re.search(r"SSID: (.+)", out)
    if m:
        ssid = m.group(1).strip()
    return {
        "ok": True, "interface": iface, "connected": bool(ssid),
        "ssid": ssid, "ip": _ip_of(iface), "state": _iface_state(iface),
        "signal": (re.search(r"signal: (-?\d+)", out).group(1) if re.search(r"signal: (-?\d+)", out) else ""),
    }


def disconnect(iface=None):
    iface = iface or (interfaces() or [""])[0]
    if not iface:
        return {"ok": False, "error": "没有无线接口"}
    _run(["pkill", "-f", f"wpa_supplicant.*{iface}"], 6)
    _run(["ip", "addr", "flush", "dev", iface], 6)
    return {"ok": True, "interface": iface}


# ---------------------------------------------------------------- 有线网络
def wired_interfaces():
    """列出真实有线网卡（排除 lo / 无线 / 虚拟接口）。"""
    out = []
    net = Path("/sys/class/net")
    if not net.is_dir():
        return out
    for d in sorted(net.iterdir()):
        name = d.name
        if name == "lo":
            continue
        if (d / "wireless").exists() or (d / "phy80211").exists():
            continue
        if not (d / "device").exists():
            continue
        try:
            if (d / "type").read_text().strip() != "1":
                continue
        except Exception:
            continue
        out.append(name)
    return out


def _carrier(iface):
    try:
        return (Path("/sys/class/net") / iface / "carrier").read_text().strip() == "1"
    except Exception:
        return False


def wired_status(iface=None):
    iface = iface or (wired_interfaces() or [""])[0]
    if not iface:
        return {"ok": False, "connected": False, "error": "没有有线网卡", "interfaces": []}
    ip = _ip_of(iface)
    return {
        "ok": True,
        "interface": iface,
        "interfaces": wired_interfaces(),
        "connected": bool(ip),
        "ip": ip,
        "state": _iface_state(iface),
        "carrier": _carrier(iface),
    }


def wired_connect(iface=None, timeout=30):
    """启用有线网卡并 DHCP 取地址（busybox udhcpc，不依赖 NetworkManager）。"""
    iface = iface or (wired_interfaces() or [""])[0]
    if not iface:
        return {"ok": False, "connected": False, "error": "没有有线网卡"}
    _run(["ip", "link", "set", iface, "up"], 8)
    ip = _ip_of(iface)
    if ip:
        return {"ok": True, "connected": True, "interface": iface, "ip": ip, "dhcp": "已有地址"}
    # 网卡 up 之后链路协商需要一点时间，先把载波等出来
    for _ in range(6):
        if _carrier(iface):
            break
        time.sleep(0.5)
    script = "/usr/share/udhcpc/default.script"
    args = ["busybox", "udhcpc", "-i", iface, "-n", "-q", "-t", "8", "-T", "2"]
    if os.path.exists(script):
        args[2:2] = ["-s", script]
    rc, out = _run(args, timeout)
    ip = _ip_of(iface)
    if not ip:
        rc2, out2 = _run(["dhclient", "-1", iface], timeout)
        out = out + out2
        ip = _ip_of(iface)
    if ip:
        err = ""
    elif not _carrier(iface):
        err = "网线未连接（网卡没有检测到载波）"
    else:
        err = "未取得地址（检查网线或 DHCP 服务）"
    return {"ok": bool(ip), "connected": bool(ip), "interface": iface, "ip": ip,
            "error": err, "dhcp": out.strip()[-200:]}
