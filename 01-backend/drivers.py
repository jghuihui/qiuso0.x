"""
QIUOS 驱动管理（drivers）
============================================
真实实现，不依赖 pciutils/usbutils：
  - 枚举 /sys/bus/pci/devices 与 /sys/bus/usb/devices
  - 通过 modalias 反查可用内核模块（modprobe -R / modules.alias）
  - 读取 /sys/.../driver 判断是否已绑定驱动
  - 解析 dmesg 中 "Direct firmware load for ... failed" 判断固件缺失
  - modprobe / rmmod 真实加载与重载

对外 API：
  scan()            -> 设备与驱动状态
  load_module(m)    -> 加载模块
  reload_module(m)  -> 卸载后重载（触发固件重新加载）
  missing_firmware()-> 缺失固件清单
  summary()         -> 汇总
"""
import os
import re
import subprocess
from pathlib import Path

# ---------- 厂商与类别映射（常见硬件，覆盖消费级主流） ----------
PCI_VENDORS = {
    "0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD/ATI",
    "0x10ec": "Realtek", "0x14e4": "Broadcom", "0x168c": "Qualcomm Atheros",
    "0x17cb": "Qualcomm", "0x14c3": "MediaTek", "0x11ab": "Marvell",
    "0x1af4": "Red Hat (virtio)", "0x1b21": "ASMedia", "0x1d0f": "Amazon",
    "0x15b3": "Mellanox", "0x8087": "Intel", "0x1814": "Ralink",
    "0x0bda": "Realtek", "0x0e8d": "MediaTek", "0x0a5c": "Broadcom",
    "0x04ca": "Lite-On", "0x13d3": "AzureWave", "0x0cf3": "Qualcomm Atheros",
}

# PCI class code 前 4 位
PCI_CLASSES = {
    "0300": "VGA 兼容显卡", "0301": "XGA 显卡", "0302": "3D 控制器",
    "0380": "显示控制器", "0200": "以太网卡", "0280": "无线网卡",
    "0281": "无线控制器", "0d10": "无线控制器", "0c03": "USB 控制器",
    "0403": "音频设备", "0401": "音频设备",
}

# 设备类别归一
def _kind(pci_class):
    c = (pci_class or "").lower().replace("0x", "")[:4]
    if c.startswith("03"):
        return "gpu"
    if c == "0280" or c == "0281" or c == "0d10":
        return "wifi"
    if c == "0200":
        return "ethernet"
    return "other"


KIND_LABEL = {"gpu": "显卡", "wifi": "无线网卡", "ethernet": "有线网卡",
              "bluetooth": "蓝牙", "other": "其他设备"}

# 驱动名 -> 面向用户的中文说明
MODULE_NOTES = {
    "i915": "Intel 核显（内核内置）",
    "amdgpu": "AMD 显卡开源驱动",
    "nouveau": "NVIDIA 开源驱动",
    "virtio_gpu": "虚拟机显卡",
    "iwlwifi": "Intel 无线网卡",
    "iwlmvm": "Intel 无线（MVM 固件接口）",
    "rtw88_pci": "Realtek 88xx 无线",
    "rtw89_pci": "Realtek 89xx 无线",
    "ath10k_pci": "Qualcomm Atheros 10k 无线",
    "ath11k_pci": "Qualcomm Atheros 11k 无线（WiFi 6/6E）",
    "mt7921e": "MediaTek MT7921（WiFi 6）",
    "mt7922e": "MediaTek MT7922",
    "brcmfmac": "Broadcom 无线",
    "r8169": "Realtek 有线网卡",
    "e1000e": "Intel 有线网卡",
    "btusb": "USB 蓝牙适配器",
    "hci_uart": "串口蓝牙（H4/BCM/QCA）",
    "bluetooth": "蓝牙核心协议栈",
}


def _read(path, default=""):
    try:
        return Path(path).read_text(errors="ignore").strip()
    except Exception:
        return default


def _read_link(path):
    try:
        return os.path.basename(os.readlink(path))
    except Exception:
        return ""


def modalias_modules(modalias, limit=6):
    """用 modprobe -R 反查 modalias 可匹配的模块（只在本机模块树内）。"""
    if not modalias:
        return []
    try:
        out = subprocess.run(["modprobe", "-R", modalias],
                             capture_output=True, text=True, timeout=5).stdout
        mods = [m.strip() for m in out.splitlines() if m.strip()]
        return mods[:limit]
    except Exception:
        return []


def _pci_devices():
    devs = []
    base = Path("/sys/bus/pci/devices")
    if not base.is_dir():
        return devs
    for d in sorted(base.iterdir()):
        cls = _read(d / "class")
        kind = _kind(cls)
        if kind == "other":
            continue
        vendor = _read(d / "vendor")
        device = _read(d / "device")
        driver = _read_link(d / "driver")
        modalias = _read(d / "modalias")
        devs.append({
            "bus": "pci", "slot": d.name,
            "vendorId": vendor, "deviceId": device,
            "vendor": PCI_VENDORS.get(vendor, vendor),
            "class": cls, "kind": kind,
            "kindLabel": KIND_LABEL.get(kind, "设备"),
            "clsLabel": PCI_CLASSES.get(cls.lower().replace("0x", "")[:4], ""),
            "driver": driver,
            "modalias": modalias,
        })
    return devs


USB_WIRELESS_CLASSES = {("e0", "01", "01"): "bluetooth", ("e0", "01", "00"): "bluetooth",
                        ("ff", "ff", "ff"): "wifi"}


def _usb_devices():
    """只挑蓝牙与无线 dongle，避免把键鼠摄像头全列出来。"""
    devs = []
    base = Path("/sys/bus/usb/devices")
    if not base.is_dir():
        return devs
    for d in sorted(base.iterdir()):
        cls = _read(d / "bDeviceClass").lower().replace("0x", "")
        sub = _read(d / "bDeviceSubClass").lower().replace("0x", "")
        proto = _read(d / "bDeviceProtocol").lower().replace("0x", "")
        if cls in ("", "00", "09", "03", "08", "0e", "ef"):
            # 具体接口类别常在接口节点，看看子节点
            iface_kind = None
            for sub_d in d.glob(f"{d.name}:*"):
                ic = _read(sub_d / "bInterfaceClass").lower().replace("0x", "")
                isub = _read(sub_d / "bInterfaceSubClass").lower().replace("0x", "")
                ipro = _read(sub_d / "bInterfaceProtocol").lower().replace("0x", "")
                if ic == "e0" and isub == "01":
                    iface_kind = "bluetooth"
                    break
                if ic == "ff" and isub == "ff" and ipro == "ff":
                    iface_kind = "wifi"
            if not iface_kind:
                continue
            kind = iface_kind
        else:
            kind = USB_WIRELESS_CLASSES.get((cls, sub, proto))
            if not kind:
                continue
        vid = _read(d / "idVendor")
        pid = _read(d / "idProduct")
        drv = ""
        for sub_d in d.glob(f"{d.name}:*"):
            drv = _read_link(sub_d / "driver")
            if drv:
                break
        devs.append({
            "bus": "usb", "slot": d.name,
            "vendorId": vid, "deviceId": pid,
            "vendor": _read(d / "manufacturer") or PCI_VENDORS.get(vid, vid),
            "product": _read(d / "product"),
            "class": f"{cls}:{sub}:{proto}", "kind": kind,
            "kindLabel": KIND_LABEL.get(kind, "设备"),
            "clsLabel": "蓝牙适配器" if kind == "bluetooth" else "无线适配器",
            "driver": drv,
            "modalias": _read(d / "modalias"),
        })
    return devs


def _loaded_modules():
    mods = set()
    base = Path("/sys/module")
    if base.is_dir():
        for m in base.iterdir():
            mods.add(m.name)
    return mods


def missing_firmware():
    """解析内核日志里的固件加载失败。"""
    result = []
    try:
        out = subprocess.run(["dmesg"], capture_output=True, text=True, timeout=6).stdout
    except Exception:
        return result
    seen = set()
    for line in out.splitlines():
        m = re.search(r"Direct firmware load for (\S+) failed", line)
        if not m:
            m = re.search(r"firmware: failed to load (\S+)", line)
        if not m:
            continue
        fw = m.group(1).rstrip(":")
        if fw in seen:
            continue
        seen.add(fw)
        p = Path("/lib/firmware") / fw
        exists = p.exists() or Path(str(p) + ".zst").exists() or Path(str(p) + ".xz").exists()
        result.append({"firmware": fw, "present": exists})
    return result


def _firmware_dir_count():
    base = Path("/lib/firmware")
    try:
        return sum(1 for _ in base.rglob("*") if _.is_file())
    except Exception:
        return 0


def scan():
    """扫描全部相关硬件并给出驱动状态。"""
    devices = _pci_devices() + _usb_devices()
    loaded = _loaded_modules()
    missing = {m["firmware"] for m in missing_firmware()}
    for dev in devices:
        drv = dev.get("driver") or ""
        cands = []
        if not drv:
            cands = modalias_modules(dev.get("modalias", ""))
            # 过滤明显不相关（比如 joydev/snd 等）
            cands = [c for c in cands if not re.match(r"^(snd|hid|usbhid|joydev|leds|wmi|video)", c)]
        dev["candidates"] = cands
        # 状态判定
        if drv:
            base_mod = drv.replace("-", "_")
            dev["state"] = "firmware-missing" if any(
                fw for fw in missing if base_mod in fw or dev["kind"] in ("wifi", "bluetooth")
            ) and missing else "ready"
            dev["stateLabel"] = "已就绪" if dev["state"] == "ready" else "固件缺失"
        elif cands:
            dev["state"] = "available"
            dev["stateLabel"] = "可安装驱动"
        else:
            dev["state"] = "unsupported"
            dev["stateLabel"] = "无匹配驱动"
        dev["note"] = MODULE_NOTES.get(drv, "") if drv else ""
    return devices


def summary():
    devs = scan()
    def cnt(k):
        return sum(1 for d in devs if d["kind"] == k)
    return {
        "total": len(devs),
        "gpu": cnt("gpu"), "wifi": cnt("wifi"), "ethernet": cnt("ethernet"),
        "bluetooth": cnt("bluetooth"),
        "ready": sum(1 for d in devs if d["state"] == "ready"),
        "available": sum(1 for d in devs if d["state"] == "available"),
        "unsupported": sum(1 for d in devs if d["state"] == "unsupported"),
        "firmwareMissing": len(missing_firmware()),
        "firmwareFiles": _firmware_dir_count(),
        "kernel": os.uname().release,
    }


def load_module(module):
    """真实加载模块；返回 (ok, 输出)。"""
    if not re.match(r"^[A-Za-z0-9_\-]+$", module or ""):
        return False, "非法模块名"
    try:
        r = subprocess.run(["modprobe", module], capture_output=True, text=True, timeout=20)
        out = (r.stdout + r.stderr).strip()
        return r.returncode == 0, out or "已加载"
    except Exception as e:
        return False, str(e)


def reload_module(module):
    """卸载后重载，用于重新触发固件加载。"""
    if not re.match(r"^[A-Za-z0-9_\-]+$", module or ""):
        return False, "非法模块名"
    try:
        subprocess.run(["modprobe", "-r", module], capture_output=True, text=True, timeout=15)
        r = subprocess.run(["modprobe", module], capture_output=True, text=True, timeout=25)
        out = (r.stdout + r.stderr).strip()
        return r.returncode == 0, out or "已重载"
    except Exception as e:
        return False, str(e)


def module_info(module):
    """modinfo 摘要，用于界面展示。"""
    if not re.match(r"^[A-Za-z0-9_\-]+$", module or ""):
        return {}
    try:
        out = subprocess.run(["modinfo", module], capture_output=True, text=True, timeout=8).stdout
    except Exception:
        return {}
    info = {}
    for line in out.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            info.setdefault(k.strip(), v.strip())
    return {
        "filename": info.get("filename", ""),
        "description": info.get("description", ""),
        "firmware": [x for x in out.splitlines() if x.startswith("firmware:")],
    }


def apply_all():
    """一键为所有可安装设备加载驱动。"""
    results = []
    for dev in scan():
        if dev["state"] != "available":
            continue
        for mod in dev["candidates"][:1]:
            ok, out = load_module(mod)
            results.append({"device": dev["slot"], "module": mod, "ok": ok, "output": out})
            if ok:
                break
    return results
