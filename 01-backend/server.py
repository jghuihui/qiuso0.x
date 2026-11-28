"""
QIUOS 统一后端服务 qiuosd
============================================
前端所有系统操作的真实后端：
  - POST /api/exec              真实命令执行（经 QIU Safe 审计）
  - POST /api/exec/confirm      确认执行被标记为 confirm 的命令
  - GET  /api/fs/list           真实目录浏览
  - POST /api/fs/mkdir|write|delete|rename  真实文件操作
  - GET  /api/fs/read           真实读取文件内容
  - GET  /api/system/*          真实系统信息
  - GET  /api/safe/*            QIU Safe 审计日志/规则/统计
  - GET  /api/session           会话状态
安全：所有命令经 QIU Safe 网关审计；文件操作限定在用户沙箱目录内。
LIVE 模式：QIUOS_BACKEND_LIVE=1 真实执行（ISO 内开启）；否则演练。
"""
import os
import re
import sys
import json
import shlex
import time
import uuid
import subprocess
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qiu_safe import safe, VERDICT_BLOCK, VERDICT_CONFIRM, VERDICT_ALLOW

app = FastAPI(title="QIUOS Backend (qiuosd)", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

LIVE = os.environ.get("QIUOS_BACKEND_LIVE", "0") == "1"
# 用户沙箱根目录：每个用户独立 home
SANDBOX_ROOT = Path(os.environ.get("QIUOS_SANDBOX_ROOT", "/home"))
# 允许执行的最大命令时长
CMD_TIMEOUT = int(os.environ.get("QIUOS_CMD_TIMEOUT", "30"))
# 会话表（cwd + 待确认命令）
_sessions = {}


def _session(sid):
    if sid not in _sessions:
        _sessions[sid] = {"cwd": None, "pending": None, "created": time.time()}
    return _sessions[sid]


def _user_home(user):
    """用户沙箱 home 路径。"""
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", str(user or "owner"))
    home = SANDBOX_ROOT / safe_name
    return home


def _resolve_safe(base, target):
    """解析路径并确保在 base 内，防止目录穿越。"""
    p = (base / str(target)).resolve() if not str(target).startswith("/") else Path(str(target)).resolve()
    base_resolved = base.resolve()
    try:
        p.relative_to(base_resolved)
    except ValueError:
        raise HTTPException(400, f"路径越界: {target}")
    return p


@app.get("/api/config")
def config():
    return {
        "live": LIVE,
        "mode": "live" if LIVE else "dry-run",
        "sandboxRoot": str(SANDBOX_ROOT),
        "safeEnabled": safe.enabled,
        "version": "0.1.0",
    }


# ==================== 命令执行 ====================
@app.post("/api/exec")
def exec_command(payload: dict):
    command = str(payload.get("command") or "").strip()
    sid = str(payload.get("session") or "default")
    user = str(payload.get("user") or "owner")
    home = _user_home(user)
    cwd = str(payload.get("cwd") or _session(sid)["cwd"] or home)

    if not command:
        return {"ok": False, "error": "空命令"}

    # QIU Safe 审计
    verdict = safe.inspect(command, user=user, cwd=cwd)
    if verdict["verdict"] == VERDICT_BLOCK:
        return {
            "ok": False, "blocked": True, "safe": verdict,
            "stdout": "", "stderr": verdict["reason"] or "命令已被 QIU Safe 拦截",
            "exitCode": -1,
        }
    if verdict["verdict"] == VERDICT_CONFIRM:
        token = uuid.uuid4().hex
        _session(sid)["pending"] = {
            "token": token, "command": command, "cwd": cwd, "user": user, "safe": verdict
        }
        return {
            "ok": False, "needConfirm": True, "confirmToken": token, "safe": verdict,
            "stdout": "", "stderr": verdict["reason"] or "此操作需二次确认",
            "exitCode": -1,
        }

    return _execute(command, sid, user, cwd, verdict)


@app.post("/api/exec/confirm")
def exec_confirm(payload: dict):
    token = str(payload.get("token") or "")
    sid = str(payload.get("session") or "default")
    sess = _session(sid)
    pending = sess.get("pending")
    if not pending or pending["token"] != token:
        return {"ok": False, "error": "无效的确认令牌"}
    sess["pending"] = None
    return _execute(pending["command"], sid, pending["user"], pending["cwd"], pending["safe"])


def _execute(command, sid, user, cwd, verdict):
    sess = _session(sid)
    home = _user_home(user)
    # 工作目录限定在用户沙箱：将传入 cwd 转换为相对 home 的路径
    cwd_path = Path(str(cwd))
    try:
        rel = "." if str(cwd_path) == str(home) else str(cwd_path.relative_to(home))
    except ValueError:
        rel = "."
    workdir = _resolve_safe(home, rel)

    if not LIVE:
        # 演练模式：返回可预览结果，不真实执行
        return {
            "ok": True, "dryRun": True, "safe": verdict,
            "stdout": f"[演练模式] 将执行: {command}\n(设置 QIUOS_BACKEND_LIVE=1 真实执行)",
            "stderr": "", "exitCode": 0, "cwd": str(workdir),
        }

    try:
        if not workdir.exists():
            workdir.mkdir(parents=True, exist_ok=True)

        # cd 是 shell 内建命令，subprocess 结束后目录不保留 —— 特殊处理持久 cwd
        cd_match = re.match(r"^\s*cd(?:\s+(.*))?\s*$", command)
        if cd_match:
            dest = (cd_match.group(1) or "").strip() or str(home)
            if dest == "~":
                dest = str(home)
            # 解析目标（相对当前 workdir）
            target = _resolve_safe(home, dest if dest.startswith("/") else str(workdir / dest).replace(str(home), "", 1).lstrip("/") or ".")
            if target.is_dir():
                sess["cwd"] = str(target)
                return {"ok": True, "safe": verdict, "stdout": "", "stderr": "", "exitCode": 0, "cwd": str(target)}
            return {"ok": False, "safe": verdict, "stdout": "", "stderr": f"cd: {dest}: No such file or directory", "exitCode": 1, "cwd": str(workdir)}

        result = subprocess.run(
            command, shell=True, cwd=str(workdir), capture_output=True, text=True,
            timeout=CMD_TIMEOUT, env={**os.environ, "HOME": str(home), "USER": user}
        )
        sess["cwd"] = str(workdir)
        return {
            "ok": result.returncode == 0, "safe": verdict,
            "stdout": result.stdout, "stderr": result.stderr,
            "exitCode": result.returncode, "cwd": str(workdir),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "safe": verdict, "stdout": "", "stderr": "命令执行超时", "exitCode": -2}
    except Exception as e:
        return {"ok": False, "safe": verdict, "stdout": "", "stderr": str(e), "exitCode": -3}


@app.get("/api/session")
def session_state(session: str = "default", user: str = "owner"):
    sess = _session(session)
    home = str(_user_home(user))
    return {"cwd": sess["cwd"] or home, "home": home, "pending": bool(sess.get("pending"))}


# ==================== 文件系统（真实读写） ====================
@app.get("/api/fs/list")
def fs_list(path: str = "", user: str = "owner"):
    home = _user_home(user)
    target = _resolve_safe(home, path or ".")
    if not LIVE:
        # 演练：返回沙箱结构预览（若存在则真实读目录名）
        try:
            entries = []
            if target.exists():
                for child in sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name)):
                    entries.append(_stat_entry(child))
            return {"ok": True, "dryRun": True, "path": str(target), "entries": entries}
        except Exception:
            return {"ok": True, "dryRun": True, "path": str(target), "entries": []}
    try:
        if not target.exists():
            target.mkdir(parents=True, exist_ok=True)
        entries = [_stat_entry(c) for c in sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name))]
        return {"ok": True, "path": str(target), "entries": entries}
    except Exception as e:
        return {"ok": False, "error": str(e), "entries": []}


def _stat_entry(p):
    st = p.stat()
    if p.is_dir():
        kind = "dir"
    elif p.is_symlink():
        kind = "symlink"
    else:
        kind = "file"
    return {
        "name": p.name,
        "type": kind,
        "size": st.st_size,
        "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime)),
        "mode": oct(st.st_mode & 0o777),
    }


@app.post("/api/fs/mkdir")
def fs_mkdir(payload: dict):
    user = str(payload.get("user") or "owner")
    path = str(payload.get("path") or "")
    target = _resolve_safe(_user_home(user), path)
    if not LIVE:
        return {"ok": True, "dryRun": True, "path": str(target)}
    try:
        target.mkdir(parents=True, exist_ok=True)
        return {"ok": True, "path": str(target)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/fs/read")
def fs_read(path: str, user: str = "owner"):
    target = _resolve_safe(_user_home(user), path)
    if not LIVE:
        return {"ok": True, "dryRun": True, "content": f"[演练模式] 读取 {path}", "path": str(target)}
    try:
        content = target.read_text(encoding="utf-8", errors="replace")
        return {"ok": True, "content": content, "path": str(target), "size": len(content)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/fs/write")
def fs_write(payload: dict):
    user = str(payload.get("user") or "owner")
    path = str(payload.get("path") or "")
    content = str(payload.get("content") or "")
    target = _resolve_safe(_user_home(user), path)
    if not LIVE:
        return {"ok": True, "dryRun": True, "path": str(target), "written": len(content)}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {"ok": True, "path": str(target), "written": len(content)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/fs/delete")
def fs_delete(payload: dict):
    user = str(payload.get("user") or "owner")
    path = str(payload.get("path") or "")
    target = _resolve_safe(_user_home(user), path)
    if not LIVE:
        return {"ok": True, "dryRun": True, "path": str(target)}
    try:
        if target.is_dir():
            target.rmdir()  # 仅允许删空目录，防止误删
        elif target.exists():
            target.unlink()
        return {"ok": True, "path": str(target)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/fs/rename")
def fs_rename(payload: dict):
    user = str(payload.get("user") or "owner")
    src = str(payload.get("src") or "")
    dst = str(payload.get("dst") or "")
    home = _user_home(user)
    source = _resolve_safe(home, src)
    dest = _resolve_safe(home, dst)
    if not LIVE:
        return {"ok": True, "dryRun": True, "src": str(source), "dst": str(dest)}
    try:
        source.rename(dest)
        return {"ok": True, "src": str(source), "dst": str(dest)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ==================== 系统信息 ====================
@app.get("/api/system/info")
def system_info():
    import platform
    uname = platform.uname()
    return {
        "system": uname.system, "node": uname.node, "release": uname.release,
        "version": uname.version, "machine": uname.machine,
        "python": platform.python_version(),
    }


@app.get("/api/system/processes")
def system_processes():
    if not LIVE:
        return {"ok": True, "dryRun": True, "processes": [
            {"pid": 1, "comm": "systemd", "user": "root"},
            {"pid": 100, "comm": "Xorg", "user": "root"},
            {"pid": 200, "comm": "chrome", "user": "owner"},
        ]}
    try:
        out = subprocess.run(["ps", "-eo", "pid,comm,user"], capture_output=True, text=True, timeout=10).stdout
        lines = out.strip().splitlines()[1:]
        procs = []
        for line in lines[:200]:
            parts = line.split(None, 2)
            if len(parts) == 3:
                procs.append({"pid": int(parts[0]), "comm": parts[1], "user": parts[2]})
        return {"ok": True, "processes": procs}
    except Exception as e:
        return {"ok": False, "error": str(e), "processes": []}


@app.post("/api/system/kill")
def system_kill(payload: dict):
    pid = int(payload.get("pid") or 0)
    sig = str(payload.get("signal") or "TERM")
    command = f"kill -{sig} {pid}"
    verdict = safe.inspect(command, user="owner")
    if verdict["verdict"] == VERDICT_BLOCK:
        return {"ok": False, "blocked": True, "safe": verdict}
    if not LIVE:
        return {"ok": True, "dryRun": True, "pid": pid, "signal": sig}
    try:
        import signal as sigmod
        signum = getattr(sigmod, "SIG" + sig.upper().replace("SIG", ""), sigmod.SIGTERM)
        os.kill(pid, signum)
        return {"ok": True, "pid": pid, "signal": sig}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ==================== QIU Safe ====================
@app.get("/api/safe/stats")
def safe_stats():
    return safe.stats()


@app.get("/api/safe/audit")
def safe_audit(limit: int = 50):
    return {"records": safe.recent(limit)}


@app.get("/api/safe/rules")
def safe_rules():
    return {"enabled": safe.enabled, "rules": safe.rule_catalog()}


@app.post("/api/safe/toggle")
def safe_toggle(payload: dict):
    enabled = bool(payload.get("enabled"))
    safe.enabled = enabled
    return {"ok": True, "enabled": safe.enabled}


@app.post("/api/safe/inspect")
def safe_inspect(payload: dict):
    """供前端预检命令（不执行）。"""
    command = str(payload.get("command") or "")
    user = str(payload.get("user") or "owner")
    return safe.inspect(command, user=user)


# ==================== 驱动管理 ====================
import drivers as drvmod


@app.get("/api/drivers")
def drivers_list():
    """枚举显卡/无线/蓝牙/网卡并返回驱动状态。"""
    if not LIVE:
        demo = [
            {"bus": "pci", "slot": "0000:00:02.0", "vendor": "Intel", "vendorId": "0x8086",
             "deviceId": "0x46a6", "kind": "gpu", "kindLabel": "显卡", "clsLabel": "VGA 兼容显卡",
             "driver": "i915", "state": "ready", "stateLabel": "已就绪",
             "note": "Intel 核显（内核内置）", "candidates": []},
            {"bus": "pci", "slot": "0000:00:14.3", "vendor": "Intel", "vendorId": "0x8086",
             "deviceId": "0x51f0", "kind": "wifi", "kindLabel": "无线网卡", "clsLabel": "无线网卡",
             "driver": "iwlwifi", "state": "ready", "stateLabel": "已就绪",
             "note": "Intel 无线网卡", "candidates": []},
            {"bus": "usb", "slot": "1-7", "vendor": "Intel", "vendorId": "0x8087",
             "deviceId": "0x0033", "kind": "bluetooth", "kindLabel": "蓝牙",
             "clsLabel": "蓝牙适配器", "driver": "btusb", "state": "ready",
             "stateLabel": "已就绪", "note": "USB 蓝牙适配器", "candidates": []},
        ]
        return {"ok": True, "dryRun": True, "devices": demo,
                "summary": {"total": 3, "gpu": 1, "wifi": 1, "ethernet": 0, "bluetooth": 1,
                            "ready": 3, "available": 0, "unsupported": 0,
                            "firmwareMissing": 0, "firmwareFiles": 3125, "kernel": "6.12.119"},
                "firmware": []}
    try:
        devs = drvmod.scan()
        return {"ok": True, "devices": devs, "summary": drvmod.summary(),
                "firmware": drvmod.missing_firmware()}
    except Exception as e:
        return {"ok": False, "error": str(e), "devices": [], "summary": {}, "firmware": []}


@app.get("/api/drivers/summary")
def drivers_summary():
    if not LIVE:
        return {"ok": True, "dryRun": True, "summary": {"ready": 3, "available": 0, "unsupported": 0}}
    try:
        return {"ok": True, "summary": drvmod.summary()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/drivers/load")
def drivers_load(payload: dict):
    module = str(payload.get("module") or "")
    if not LIVE:
        return {"ok": True, "dryRun": True, "module": module, "output": "演练模式"}
    ok, out = drvmod.load_module(module)
    safe.inspect(f"modprobe {module}", user="owner")
    return {"ok": ok, "module": module, "output": out}


@app.post("/api/drivers/reload")
def drivers_reload(payload: dict):
    module = str(payload.get("module") or "")
    if not LIVE:
        return {"ok": True, "dryRun": True, "module": module, "output": "演练模式"}
    ok, out = drvmod.reload_module(module)
    return {"ok": ok, "module": module, "output": out}


@app.post("/api/drivers/apply-all")
def drivers_apply_all():
    if not LIVE:
        return {"ok": True, "dryRun": True, "results": []}
    try:
        return {"ok": True, "results": drvmod.apply_all()}
    except Exception as e:
        return {"ok": False, "error": str(e), "results": []}


@app.get("/api/drivers/firmware")
def drivers_firmware():
    if not LIVE:
        return {"ok": True, "dryRun": True, "missing": [], "files": 3125}
    try:
        return {"ok": True, "missing": drvmod.missing_firmware(),
                "files": drvmod.summary().get("firmwareFiles", 0)}
    except Exception as e:
        return {"ok": False, "error": str(e), "missing": [], "files": 0}


@app.post("/api/drivers/bt-power")
def drivers_bt_power(payload: dict):
    """开关蓝牙射频（写 /sys/class/rfkill 与 systemctl）。"""
    on = bool(payload.get("on", True))
    if not LIVE:
        return {"ok": True, "dryRun": True, "on": on}
    try:
        subprocess.run(["systemctl", "start" if on else "stop", "bluetooth"],
                       capture_output=True, timeout=15)
        return {"ok": True, "on": on}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ==================== 无线网络 ====================
import wifi as wifimod


@app.get("/api/net/wifi/interfaces")
def net_wifi_ifaces():
    if not LIVE:
        return {"ok": True, "dryRun": True, "interfaces": ["wlan0"]}
    return {"ok": True, "interfaces": wifimod.interfaces()}


@app.get("/api/net/wifi/scan")
def net_wifi_scan(interface: str = ""):
    if not LIVE:
        return {"ok": True, "dryRun": True, "interface": "wlan0", "networks": [
            {"ssid": "QIU-Lab", "signal": -48, "signalLabel": "极佳", "secure": True, "bssid": "00:11:22:33:44:55"},
            {"ssid": "Guest", "signal": -67, "signalLabel": "一般", "secure": False, "bssid": "00:11:22:33:44:66"},
        ]}
    return wifimod.scan(interface or None)


@app.post("/api/net/wifi/connect")
def net_wifi_connect(payload: dict):
    iface = str(payload.get("interface") or "")
    ssid = str(payload.get("ssid") or "")
    psk = str(payload.get("password") or "")
    if not LIVE:
        return {"ok": True, "dryRun": True, "interface": iface or "wlan0", "ssid": ssid, "ip": "10.0.0.2"}
    return wifimod.connect(iface or (wifimod.interfaces() or [""])[0], ssid, psk)


@app.get("/api/net/wifi/status")
def net_wifi_status(interface: str = ""):
    if not LIVE:
        return {"ok": True, "dryRun": True, "connected": True, "ssid": "QIU-Lab", "ip": "10.0.0.2"}
    return wifimod.status(interface or None)


@app.post("/api/net/wifi/disconnect")
def net_wifi_disconnect(payload: dict):
    if not LIVE:
        return {"ok": True, "dryRun": True}
    return wifimod.disconnect(payload.get("interface") or None)


# ==================== 有线网络 ====================
@app.get("/api/net/eth/status")
def net_eth_status(interface: str = ""):
    if not LIVE:
        return {"ok": True, "dryRun": True, "connected": True, "interface": "eth0",
                "interfaces": ["eth0"], "ip": "10.0.0.2", "carrier": True}
    return wifimod.wired_status(interface or None)


@app.post("/api/net/eth/connect")
def net_eth_connect(payload: dict):
    if not LIVE:
        return {"ok": True, "dryRun": True, "connected": True, "ip": "10.0.0.2"}
    return wifimod.wired_connect(str(payload.get("interface") or "") or None)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8890, log_level="warning")
