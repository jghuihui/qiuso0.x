#!/usr/bin/env python3
"""QIUOS 图标 PNG -> SVG 迁移脚本（幂等）

动作：
1. 把 Theme/Icon/App_icon/*.png 的引用改为 Theme/Icon/svg/*.svg
2. 把 Fluent_logo(.dark).png 引用改为 qiuos-logo(-dark).svg
3. 裸文件名（'tips.png' 等，catalog / iconRenames 内）改为 .svg
4. 从资源清单 resource-manifest.js 删除已废弃的 png 条目
5. 删除 png 图标文件
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "desktop" / "FluentOS-On-Web"

APP_ICONS = [
    "app_error", "app_gallery", "App_package", "browser", "calculator", "camera",
    "clock", "created_app", "developer_center", "files", "media", "notes",
    "photos", "settings", "Taskmgr", "terminal", "tips", "weather", "wechat",
]

TARGETS = []
for pat in ("*.html", "*.css"):
    TARGETS += list(DESKTOP.glob(pat))
for d in ("js", "css"):
    TARGETS += [p for p in (DESKTOP / d).rglob("*") if p.suffix in (".js", ".css", ".html")]

changed_files = 0
stats = {"path": 0, "bare": 0}

for f in TARGETS:
    if "manifest" in f.name:
        continue
    try:
        src = f.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    orig = src

    # logo
    src = src.replace("Theme/Icon/Fluent_logo_dark.png", "Theme/Icon/svg/qiuos-logo-dark.svg")
    src = src.replace("Theme/Icon/Fluent_logo.png", "Theme/Icon/svg/qiuos-logo.svg")
    # 应用图标目录 + 扩展名
    src = src.replace("Theme/Icon/App_icon/", "Theme/Icon/svg/")
    src, n1 = re.subn(r"(Theme/Icon/svg/[A-Za-z0-9_]+)\.png", r"\1.svg", src)
    stats["path"] += n1

    # 裸文件名（带引号，且不在路径中）
    for name in APP_ICONS:
        for q in ("'", '"'):
            old = f"{q}{name}.png{q}"
            new = f"{q}{name}.svg{q}"
            if old in src:
                stats["bare"] += src.count(old)
                src = src.replace(old, new)

    if src != orig:
        f.write_text(src, encoding="utf-8")
        changed_files += 1

print(f"已改写 {changed_files} 个文件；路径替换 {stats['path']} 处，裸名替换 {stats['bare']} 处")

# --- 清单清理 ---
man = DESKTOP / "js" / "core" / "resource-manifest.js"
text = man.read_text(encoding="utf-8")
removed = 0
lines = []
for line in text.splitlines(keepends=True):
    if re.search(r'"Theme/Icon/(App_icon/[^"]+\.png|Fluent_logo(_dark)?\.png)"\s*:', line):
        removed += 1
        continue
    lines.append(line)
man.write_text("".join(lines), encoding="utf-8")
print(f"清单移除 {removed} 条 png 图标条目")

# --- 删除 png ---
icon_dir = DESKTOP / "Theme" / "Icon" / "App_icon"
pngs = sorted(icon_dir.glob("*.png")) if icon_dir.exists() else []
for p in pngs:
    p.unlink()
for name in ("Fluent_logo.png", "Fluent_logo_dark.png"):
    p = DESKTOP / "Theme" / "Icon" / name
    if p.exists():
        p.unlink()
if icon_dir.exists() and not any(icon_dir.iterdir()):
    icon_dir.rmdir()
print(f"已删除 {len(pngs)} 个应用图标 png 及 2 个 logo png，App_icon 目录已移除")
