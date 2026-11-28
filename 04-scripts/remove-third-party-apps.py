#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QIUOS 定制脚本：从 FluentOS-On-Web 底座移除全部第三方应用及其图标。
步骤：
1. pwa-catalog.js 仅保留 isNative:true 的核心应用
2. appshop.js 清理 iconRenames 中的第三方图标映射
3. resource-manifest.js / storage-manifest.js 移除第三方图标条目
4. 删除 Theme/Icon/App_icon 下的第三方图标文件（保留系统核心图标）
系统原生应用（js/apps/）与核心图标全部保留。
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "desktop" / "FluentOS-On-Web"
CATALOG = ROOT / "js" / "third_parts_apps" / "pwa-catalog.js"
ICON_DIR = ROOT / "Theme" / "Icon" / "App_icon"
APPSHOP = ROOT / "js" / "apps" / "appshop.js"
MANIFESTS = [
    ROOT / "js" / "core" / "resource-manifest.js",
    ROOT / "js" / "core" / "storage-manifest.js",
]


def original_catalog() -> str:
    """从 git 读取原始 catalog，提取完整第三方图标集合。"""
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "show", "HEAD:js/third_parts_apps/pwa-catalog.js"],
            text=True,
        )
    except subprocess.CalledProcessError:
        return CATALOG.read_text(encoding="utf-8")


def main() -> None:
    # 1) catalog 只保留核心应用
    src = original_catalog()
    blocks = re.findall(r"    \{.*?\n    \}", src, re.S)
    native = [b for b in blocks if "isNative: true" in b]
    third = [b for b in blocks if "isNative: true" not in b]
    header = (
        "/**\n"
        " * QIUOS 应用目录\n"
        " * 基于 FluentOS-On-Web，已移除全部第三方 PWA 应用，仅保留系统内置核心应用。\n"
        " */\n\n"
        "window.FluentPWACatalog = [\n"
    )
    CATALOG.write_text(header + ",\n".join(native) + "\n];\n", encoding="utf-8")

    # 2) 收集第三方图标集合
    def field(block: str, name: str) -> str | None:
        m = re.search(name + r":\s*'([^']+)'", block)
        return m.group(1) if m else None

    third_icons = {field(b, "icon") for b in third if field(b, "icon")}
    print(f"第三方应用: {len(third)}，第三方图标: {len(third_icons)}")

    # 3) 清理 appshop.js 的 iconRenames 第三方条目
    ap = APPSHOP.read_text(encoding="utf-8")
    lines = ap.splitlines(keepends=True)
    icon_basenames = {ic.lower() for ic in third_icons}
    kept_lines, in_renames, removed_renames = [], False, 0
    for line in lines:
        if re.search(r"iconRenames\s*:\s*\{", line):
            in_renames = True
            kept_lines.append(line)
            continue
        if in_renames and re.match(r"\s*\},", line):
            in_renames = False
            kept_lines.append(line)
            continue
        if in_renames:
            m = re.search(r":\s*'([^']+)'", line)
            if m and m.group(1).lower() in icon_basenames:
                removed_renames += 1
                continue
        kept_lines.append(line)
    APPSHOP.write_text("".join(kept_lines), encoding="utf-8")
    print(f"appshop.js iconRenames 清理: {removed_renames} 条")

    # 4) 从 manifests 移除第三方图标条目
    for mf in MANIFESTS:
        text = mf.read_text(encoding="utf-8")
        orig_len = len(text)
        out_lines = []
        for line in text.splitlines(keepends=True):
            if any(f"App_icon/{ic}\"" in line or f"App_icon/{ic}'" in line for ic in third_icons):
                continue
            # storage-manifest 是单行 JSON，需特殊处理
            out_lines.append(line)
        text = "".join(out_lines)
        if len(text) == orig_len:  # 单行 JSON，用正则剔除
            for ic in third_icons:
                text = re.sub(
                    r'"Theme/Icon/App_icon/' + re.escape(ic) + r'":\{[^}]*\},',
                    "",
                    text,
                )
        mf.write_text(text, encoding="utf-8")
        print(f"{mf.name} 清理完成")

    # 5) 删除第三方图标文件
    deleted = 0
    for ic in third_icons:
        f = ICON_DIR / ic
        if f.exists():
            f.unlink()
            deleted += 1
    print(f"已删除图标文件: {deleted}")
    print(f"App_icon 剩余: {len(list(ICON_DIR.iterdir()))}")


if __name__ == "__main__":
    main()
