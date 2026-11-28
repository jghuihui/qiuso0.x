"""
QIU Safe For Linux - 命令安全审计网关
============================================
保护 QIUOS 免受：
  1. 格机攻击（格式化分区/破坏分区表/覆盖磁盘）
  2. 恶意脚本（curl|sh、wget|sh、base64 编码执行、反弹 shell）
  3. 危险删除（rm -rf /、删除系统关键目录）

设计：在执行任何命令前审计，返回裁决 allow / block / confirm，
并附风险等级、分类、命中规则、人类可读说明。所有裁决写入审计日志。
"""
import os
import re
import json
import time
import threading
from datetime import datetime

AUDIT_LOG = os.environ.get("QIU_SAFE_AUDIT_LOG", "/var/log/qiuos-safe-audit.jsonl")

# 本地兜底（当 /var/log 不可写时）
_LOCAL_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qiu-safe-audit.jsonl")

VERDICT_ALLOW = "allow"
VERDICT_BLOCK = "block"
VERDICT_CONFIRM = "confirm"

# 系统关键路径（防格机/防删除）
CRITICAL_PATHS = [
    "/", "/boot", "/boot/efi", "/etc", "/usr", "/bin", "/sbin", "/lib",
    "/lib64", "/var", "/var/lib", "/proc", "/sys", "/dev", "/opt/qiuos",
]

# 磁盘设备正则
DISK_DEVICE = re.compile(r"/dev/(sd[a-z]|nvme\d+n\d+|hd[a-z]|vd[a-z]|xvd[a-z]|mmcblk\d+)(p\d+)?")


class Rule:
    def __init__(self, rid, category, severity, pattern, description, verdict=VERDICT_BLOCK, flags=0):
        self.id = rid
        self.category = category
        self.severity = severity          # critical / high / medium
        self.regex = re.compile(pattern, flags)
        self.description = description
        self.verdict = verdict


# 规则集：顺序匹配，命中即裁决（block 优先）
RULES = [
    # ---------- 防格机：磁盘格式化/分区破坏 ----------
    Rule("FMT-001", "disk-format", "critical",
         r"\bmkfs(\.[a-z0-9]+)?\b", "检测到磁盘格式化命令（mkfs），可导致数据永久丢失"),
    Rule("FMT-002", "disk-format", "critical",
         r"\b(dd|ddrescue)\b[^|#]*\bof\s*=\s*/dev/", "检测到直接写磁盘设备（dd of=/dev/...），可破坏分区表"),
    Rule("FMT-003", "disk-format", "critical",
         r"\b(fdisk|parted|gdisk|sgdisk|sfdisk|cfdisk)\b[^|#]*(--?w|write|mklabel|mktable|mkpart|delete)",
         "检测到分区表修改操作，可导致系统无法启动"),
    Rule("FMT-004", "disk-format", "critical",
         r"\bwipefs\b", "检测到擦除文件系统签名（wipefs）"),
    Rule("FMT-005", "disk-format", "critical",
         r"\bshred\b[^|#]*/dev/", "检测到覆写磁盘设备（shred /dev/...）"),
    Rule("FMT-006", "disk-format", "critical",
         r"\bmkswap\b|\bmkswap\b", "检测到创建交换分区签名，可能破坏磁盘"),
    Rule("FMT-007", "disk-format", "high",
         r"\bdd\b[^|#]*\bif\s*=\s*/dev/(zero|urandom)\b[^|#]*\bof\s*=\s*/", "检测到用随机/零数据覆盖文件"),

    # ---------- 防恶意脚本：下载即执行 / 编码执行 / 反弹 shell ----------
    Rule("MAL-001", "malicious-script", "critical",
         r"\b(curl|wget)\b[^|#]*\|\s*(ba)?sh\b", "检测到下载并直接执行脚本（curl/wget | sh），可能运行恶意代码"),
    Rule("MAL-002", "malicious-script", "critical",
         r"\b(curl|wget)\b[^|#]*-o\s+\S+\s*;\s*(ba)?sh\s+\S+", "检测到下载脚本后执行"),
    Rule("MAL-003", "malicious-script", "critical",
         r"\bbase64\b[^|#]*(-d|--decode)[^|#]*\|\s*(ba)?sh\b", "检测到 base64 解码后执行（常用于隐藏恶意载荷）"),
    Rule("MAL-004", "malicious-script", "critical",
         r"\bbash\s+-i\s*>&?\s*/dev/tcp/", "检测到反弹 shell（/dev/tcp），可能连接攻击者主机"),
    Rule("MAL-005", "malicious-script", "critical",
         r"\bnc\b[^|#]*(-e|--exec)\s+/(bin/)?(ba)?sh\b", "检测到 netcat 反弹 shell"),
    Rule("MAL-006", "malicious-script", "high",
         r"\beval\b\s*[\"']?\$\(", "检测到 eval 动态执行，可能运行拼接的恶意命令"),
    Rule("MAL-007", "malicious-script", "critical",
         r":\(\)\s*\{\s*:\|:\s*&\s*\}\s*;", "检测到 fork 炸弹（:(){ :|:& };:），可耗尽系统资源"),
    Rule("MAL-008", "malicious-script", "high",
         r"\bchmod\b[^|#]*777\s+/(etc|usr|bin|sbin|boot|var)\b", "检测到放宽系统目录权限"),

    # ---------- 危险删除 ----------
    Rule("DEL-001", "dangerous-delete", "critical",
         r"\brm\b[^|#]*(-[a-z]*[rR][a-z]*|--recursive)[^|#]*(^|\s)/(?:\s|$|$)", "检测到递归删除根目录（rm -rf /），将 destroying 系统"),
    Rule("DEL-002", "dangerous-delete", "critical",
         r"\brm\b[^|#]*(-[a-z]*[rR][a-z]*)[^|#]*\s/(etc|usr|bin|sbin|boot|var|lib|opt/qiuos)(\s|$)",
         "检测到递归删除系统关键目录"),
    Rule("DEL-003", "dangerous-delete", "high",
         r"\b(chown|chmod)\b[^|#]*-R[^|#]*\s/(etc|usr|bin|sbin|boot|var)(\s|$)", "检测到递归修改系统目录权限/属主"),

    # ---------- 需二次确认的中危操作 ----------
    Rule("CNF-001", "sensitive-op", "medium",
         r"\bsystemctl\b[^|#]*\b(reboot|poweroff|halt)\b", "系统重启/关机操作", VERDICT_CONFIRM),
    Rule("CNF-002", "sensitive-op", "medium",
         r"\b(shutdown|reboot)\b", "系统重启/关机操作", VERDICT_CONFIRM),
    Rule("CNF-003", "sensitive-op", "medium",
         r"\bapt(-get)?\b[^|#]*\b(remove|purge|autoremove)\b", "软件包卸载操作", VERDICT_CONFIRM),

    # ---------- 驱动与内核模块 ----------
    Rule("DRV-001", "driver", "critical",
         r"\brmmod\b[^|#]*\b(i915|amdgpu|nouveau|nvme|sd_mod|ext4|overlay|virtio_pci)\b",
         "卸载关键驱动模块会导致显示/磁盘立即失效", VERDICT_CONFIRM),
    Rule("DRV-002", "driver", "high",
         r"\bmodprobe\s+-r\b[^|#]*\b(i915|amdgpu|nouveau|nvme|sd_mod|ext4)\b",
         "卸载关键驱动模块（modprobe -r）", VERDICT_CONFIRM),
    Rule("DRV-003", "driver", "medium",
         r"\becho\s+[01]\s*>\s*/sys/class/rfkill/", "直接改写射频开关状态", VERDICT_CONFIRM),

    # ---------- 系统安装 / 在线更新 ----------
    Rule("UPD-001", "system-install", "critical",
         r"\bqiu-install\b[^|#]*--yes", "执行磁盘安装/重装（会擦除系统分区）", VERDICT_CONFIRM),
    Rule("UPD-002", "system-install", "high",
         r"\bqiu-update\s+apply\b", "触发在线更新重装流程", VERDICT_CONFIRM),

    # ---------- 凭据与隐私 ----------
    Rule("PRV-001", "privacy", "high",
         r"\b(cat|less|more|head|tail|grep)\b[^|#]*/etc/(shadow|gshadow)\b",
         "读取系统口令哈希文件", VERDICT_CONFIRM),
    Rule("PRV-002", "privacy", "medium",
         r"\b(cat|less|more|head|tail)\b[^|#]*\.ssh/id_(rsa|ed25519|ecdsa)\b",
         "读取 SSH 私钥文件", VERDICT_CONFIRM),
]

# 前置斜杠规避检测：命令中出现 /dev/sdX 但非只读用途
DISK_READ_CONTEXT = re.compile(r"\b(lsblk|fdisk\s+-l|df|mount|blockdev\s+--get|smartctl|hdparm)\b")

# 提权前缀：审计前剥离，防止用 sudo/doas/pkexec 绕过规则
PRIVILEGE_PREFIX = re.compile(r"\b(?:sudo|doas|pkexec)\b(?:\s+-\w+)*\s+", re.I)

# 递归删除的致命目标（根目录、/* 通配、系统关键目录）
_DEL_KILL_TARGET = re.compile(
    r"(?:^|\s)(/(?:\*|(?:etc|usr|bin|sbin|lib|lib64|var|boot|dev|proc|sys|opt|home|root)(?:/\*)?))(?=[\s'\";$]|$)",
    re.I,
)


def _check_dangerous_delete(cmd):
    """专门识别“递归删除根/系统目录”（sudo rm -rf /* 等变体），返回裁决片段或 None。"""
    s = PRIVILEGE_PREFIX.sub("", cmd)
    if not re.search(r"\brm\b", s, re.I):
        return None
    if not re.search(r"-(?:[a-z]*[rR][a-z]*|--recursive)\b", s, re.I):
        return None
    m = _DEL_KILL_TARGET.search(s)
    if not m:
        return None
    return {
        "verdict": VERDICT_BLOCK,
        "severity": "critical",
        "category": "dangerous-delete",
        "rule": "DEL-ROOT",
        "reason": "检测到递归删除系统关键路径 " + m.group(1)
        + "（如 sudo rm -rf /*），将彻底摧毁系统",
    }


class QIUSafe:
    def __init__(self, audit_log=AUDIT_LOG, enabled=True):
        self.enabled = enabled
        self.audit_log = audit_log
        self._lock = threading.Lock()
        self._stats = {"checked": 0, "allowed": 0, "blocked": 0, "confirmed": 0}
        self._ensure_log()

    def _ensure_log(self):
        for path in (self.audit_log, _LOCAL_LOG):
            try:
                d = os.path.dirname(path)
                if d and not os.path.isdir(d):
                    os.makedirs(d, exist_ok=True)
                with open(path, "a", encoding="utf-8"):
                    pass
            except Exception:
                pass

    def _write_audit(self, record):
        line = json.dumps(record, ensure_ascii=False) + "\n"
        for path in (self.audit_log, _LOCAL_LOG):
            try:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line)
                break
            except Exception:
                continue

    def stats(self):
        with self._lock:
            return dict(self._stats)

    def recent(self, limit=50):
        records = []
        for path in (self.audit_log, _LOCAL_LOG):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            records.append(json.loads(line))
                        except Exception:
                            pass
            except Exception:
                continue
            if records:
                break
        return records[-limit:][::-1]

    def inspect(self, command, user="unknown", cwd=None):
        """审计命令，返回裁决字典。"""
        cmd = str(command or "").strip()
        result = {
            "command": cmd,
            "user": user,
            "cwd": cwd,
            "time": datetime.now().isoformat(timespec="seconds"),
            "verdict": VERDICT_ALLOW,
            "severity": "none",
            "category": None,
            "rule": None,
            "reason": None,
            "note": None,
        }

        if not self.enabled or not cmd:
            return result

        with self._lock:
            self._stats["checked"] += 1

        # 磁盘设备引用提醒（非只读上下文）
        if DISK_DEVICE.search(cmd) and not DISK_READ_CONTEXT.search(cmd):
            result["note"] = "命令引用了磁盘设备，QIU Safe 已重点关注。"

        # 致命删除优先拦截（sudo/doas/pkexec 前缀 + /* 通配）
        dd = _check_dangerous_delete(cmd)
        if dd:
            result.update(dd)
            with self._lock:
                self._stats["blocked"] += 1
            self._write_audit(result)
            return result

        # 逐条规则匹配
        hit = None
        for rule in RULES:
            if rule.regex.search(cmd):
                hit = rule
                break

        if hit:
            result["verdict"] = hit.verdict
            result["severity"] = hit.severity
            result["category"] = hit.category
            result["rule"] = hit.id
            result["reason"] = hit.description
        else:
            with self._lock:
                self._stats["allowed"] += 1

        if result["verdict"] == VERDICT_BLOCK:
            with self._lock:
                self._stats["blocked"] += 1
        elif result["verdict"] == VERDICT_CONFIRM:
            with self._lock:
                self._stats["confirmed"] += 1

        self._write_audit(result)
        return result

    def rule_catalog(self):
        return [
            {
                "id": r.id, "category": r.category, "severity": r.severity,
                "description": r.description, "verdict": r.verdict,
            }
            for r in RULES
        ]


# 全局单例
safe = QIUSafe()
