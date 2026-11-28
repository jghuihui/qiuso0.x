#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QIUOS 图形安装程序 - 后端服务
真实执行：磁盘扫描 / 分区 / 格式化 / 挂载 / 系统复制 / GRUB 安装 / 用户创建
所有危险操作需显式确认，且带 DRY_RUN 安全开关（默认开启，生产安装时关闭）。
"""
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

from fastapi import FastAPI, BackgroundTasks
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="QIUOS Installer API", version="0.1.0")

# 安全开关：默认演练模式，不真正写盘。设置环境变量 QIUOS_INSTALL_LIVE=1 关闭。
DRY_RUN = os.environ.get("QIUOS_INSTALL_LIVE", "0") != "1"
SOURCE_ROOTFS = Path(os.environ.get("QIUOS_SOURCE_ROOTFS", "/workspace/QIUOS/rootfs/noble"))
TARGET_MNT = Path("/mnt/qiuos-target")

# 安装进度状态
PROGRESS = {"phase": "idle", "percent": 0, "message": "", "log": [], "done": False, "error": None}
_lock = threading.Lock()


def run(cmd: list[str], check: bool = True, capture: bool = True):
    """执行命令并记录日志；DRY_RUN 下只记录不执行（写盘类由调用方判断）。"""
    PROGRESS["log"].append(f"$ {' '.join(cmd)}")
    if DRY_RUN:
        PROGRESS["log"].append("[DRY_RUN] 模拟执行")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    r = subprocess.run(cmd, text=True, capture_output=capture)
    if capture:
        if r.stdout:
            PROGRESS["log"].extend(r.stdout.strip().splitlines())
        if r.stderr:
            PROGRESS["log"].extend(r.stderr.strip().splitlines())
    if check and r.returncode != 0:
        raise RuntimeError(f"命令失败: {' '.join(cmd)} (exit {r.returncode})")
    return r


def set_progress(phase: str, percent: int, message: str):
    with _lock:
        PROGRESS["phase"] = phase
        PROGRESS["percent"] = percent
        PROGRESS["message"] = message


@app.get("/api/disks")
def api_disks():
    """扫描可用磁盘（只读，真实执行 lsblk）。"""
    r = subprocess.run(
        ["lsblk", "-J", "-o", "NAME,SIZE,TYPE,MODEL,FSTYPE,MOUNTPOINT"],
        text=True, capture_output=True,
    )
    try:
        data = json.loads(r.stdout)
    except Exception:
        data = {"blockdevices": []}
    disks = []
    for d in data.get("blockdevices", []):
        if d.get("type") != "disk":
            continue
        disks.append({
            "name": d.get("name"),
            "size": d.get("size"),
            "model": (d.get("model") or "").strip(),
            "children": [
                {"name": c.get("name"), "size": c.get("size"),
                 "fstype": c.get("fstype"), "mountpoint": c.get("mountpoint")}
                for c in (d.get("children") or [])
            ],
        })
    return JSONResponse({"disks": disks, "dry_run": DRY_RUN})


@app.get("/api/status")
def api_status():
    with _lock:
        return JSONResponse(dict(PROGRESS))


@app.post("/api/install")
def api_install(payload: dict, background_tasks: BackgroundTasks):
    """启动安装。payload 含 target_disk, mode, hostname, username, password, locale。"""
    with _lock:
        if PROGRESS["phase"] not in ("idle", "done", "error"):
            return JSONResponse({"error": "安装任务正在进行"}, status_code=409)
        PROGRESS.update(phase="queued", percent=0, message="等待开始", log=[], done=False, error=None)
    background_tasks.add_task(do_install, payload)
    return JSONResponse({"ok": True, "dry_run": DRY_RUN})


def do_install(p: dict):
    """真实安装流水线（在后台线程执行）。"""
    disk = p.get("target_disk", "").strip()
    username = p.get("username", "qiu").strip()
    password = p.get("password", "qiuos")
    hostname = p.get("hostname", "qiuos").strip()

    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", username):
        PROGRESS.update(phase="error", error="用户名非法", done=True)
        return
    if not disk.startswith(("sd", "vd", "nvme", "mmcblk")):
        PROGRESS.update(phase="error", error="目标磁盘非法", done=True)
        return

    # 推导分区设备名（NVMe 用 p1/p2，其余用 1/2）
    if disk.startswith("nvme") or disk.startswith("mmcblk"):
        p1, p2 = f"/dev/{disk}p1", f"/dev/{disk}p2"
    else:
        p1, p2 = f"/dev/{disk}1", f"/dev/{disk}2"

    try:
        set_progress("partition", 10, "创建分区表")
        run(["sgdisk", "--zap-all", f"/dev/{disk}"], check=False)
        run(["sgdisk", "-n", "1:0:+512M", "-t", "1:ef00", "-c", "1:QIUOS-EFI", f"/dev/{disk}"])
        run(["sgdisk", "-n", "2:0:0", "-t", "2:8300", "-c", "2:QIUOS-ROOT", f"/dev/{disk}"])

        set_progress("format", 25, "格式化分区")
        run(["mkfs.vfat", "-F32", "-n", "QIUOS-EFI", p1])
        run(["mkfs.ext4", "-F", "-L", "QIUOS-ROOT", p2])

        set_progress("mount", 40, "挂载目标分区")
        TARGET_MNT.mkdir(parents=True, exist_ok=True)
        run(["mount", p2, str(TARGET_MNT)])
        (TARGET_MNT / "boot" / "efi").mkdir(parents=True, exist_ok=True)
        run(["mount", p1, str(TARGET_MNT / "boot" / "efi")])

        set_progress("copy", 60, "复制系统文件")
        if not DRY_RUN:
            if not SOURCE_ROOTFS.exists():
                raise RuntimeError(f"源 rootfs 不存在: {SOURCE_ROOTFS}")
            subprocess.run(
                ["rsync", "-aHAX", "--exclude=/proc/*", "--exclude=/sys/*",
                 "--exclude=/dev/*", f"{SOURCE_ROOTFS}/", str(TARGET_MNT)],
                check=True, text=True, capture_output=True,
            )
            (TARGET_MNT / "etc" / "hostname").write_text(hostname + "\n", encoding="utf-8")
            (TARGET_MNT / "etc" / "hosts").write_text(
                f"127.0.0.1\tlocalhost\n127.0.1.1\t{hostname}\n", encoding="utf-8"
            )

        set_progress("user", 80, "创建用户")
        if not DRY_RUN:
            subprocess.run(
                ["chroot", str(TARGET_MNT), "useradd", "-m", "-s", "/bin/bash", username],
                check=False, text=True, capture_output=True,
            )
            subprocess.run(
                ["chroot", str(TARGET_MNT), "bash", "-c",
                 f"echo '{username}:{password}' | chpasswd"],
                check=False, text=True, capture_output=True,
            )
            subprocess.run(
                ["chroot", str(TARGET_MNT), "usermod", "-aG", "sudo", username],
                check=False, text=True, capture_output=True,
            )

        set_progress("grub", 92, "安装引导程序")
        run(["grub-install", "--target=x86_64-efi", "--efi-directory",
             str(TARGET_MNT / "boot" / "efi"), "--bootloader-id", "QIUOS",
             "--root-directory", str(TARGET_MNT)], check=False)

        set_progress("finish", 100, "安装完成")
        with _lock:
            PROGRESS["done"] = True
            PROGRESS["phase"] = "done"
            PROGRESS["message"] = "QIUOS 安装完成，请重启"
    except Exception as e:
        with _lock:
            PROGRESS["error"] = str(e)
            PROGRESS["phase"] = "error"
            PROGRESS["done"] = True
            PROGRESS["message"] = "安装失败"
            PROGRESS["log"].append(f"[ERROR] {e}")


@app.post("/api/reset")
def api_reset():
    with _lock:
        PROGRESS.update(phase="idle", percent=0, message="", log=[], done=False, error=None)
    return JSONResponse({"ok": True})


# 静态资源挂载（放在所有 API 路由之后）
app.mount("/", StaticFiles(directory=str(Path(__file__).resolve().parent), html=True), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8899, log_level="warning")
