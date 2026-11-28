#!/usr/bin/env python3
"""QIUOS SVG 图标生成器
统一设计规范：48x48 画布、12px 圆角深蓝底(#0B1220)、科技蓝描边(#38BDF8)、
纯色填充(stroke 为主)、无渐变、stroke-linecap round。
生成到 Theme/Icon/svg/ ，可重复执行（幂等）。
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "desktop" / "FluentOS-On-Web"
OUT = DESKTOP / "Theme" / "Icon" / "svg"

BG = "#0B1220"
STROKE = "#38BDF8"
ACCENT = "#7DD3FC"

HEAD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48" '
    'role="img" aria-label="{label}">'
    f'<rect x="0" y="0" width="48" height="48" rx="11" fill="{BG}"/>'
    '<g fill="none" stroke="{s}" stroke-width="2.2" stroke-linecap="round" '
    'stroke-linejoin="round">{body}</g></svg>'
)

# name -> (中文标签, 内部图形)
ICONS = {
    "files": ("文件", '<path d="M12.6 14h6.8l2.9 3.3h13.1A2.6 2.6 0 0 1 38 19.9v12.6A2.6 2.6 0 0 1 35.4 35.1H12.6A2.6 2.6 0 0 1 10 32.5V16.6A2.6 2.6 0 0 1 12.6 14Z"/>'
                     '<path d="M10 22.2h28" stroke-opacity=".45"/>'),
    "settings": ("设置", '<path d="M12.8 16.8h22.4M12.8 24h22.4M12.8 31.2h22.4" stroke-opacity=".55"/>'
                       '<circle cx="19.4" cy="16.8" r="3.1" fill="#0B1220"/>'
                       '<circle cx="28.6" cy="24" r="3.1" fill="#0B1220"/>'
                       '<circle cx="21.6" cy="31.2" r="3.1" fill="#0B1220"/>'),
    "terminal": ("终端", '<rect x="8.6" y="11.6" width="30.8" height="24.8" rx="3.6"/>'
                       '<path d="M14.6 20.4l4.2 4-4.2 4"/><path d="M22.8 28.8h9.4"/>'),
    "browser": ("浏览器", '<circle cx="24" cy="24" r="13"/><path d="M11.2 24h25.6"/>'
                        '<ellipse cx="24" cy="24" rx="6" ry="13"/>'),
    "calculator": ("计算器", '<rect x="13.2" y="9.4" width="21.6" height="29.2" rx="3.6"/>'
                          '<rect x="17.2" y="13.8" width="13.6" height="5.2" rx="1.6"/>'
                          '<path d="M18.2 24.6h.01M24 24.6h.01M29.8 24.6h.01'
                          'M18.2 30h.01M24 30h.01M29.8 30h.01M18.2 35.4h.01M24 35.4h.01M29.8 35.4h.01"/>'),
    "clock": ("时钟", '<circle cx="24" cy="24" r="13"/><path d="M24 15.6V24l5.6 3.6"/>'),
    "notes": ("便笺", '<path d="M12 12.6A2.6 2.6 0 0 1 14.6 10h13.2l8.2 8.2v19.2A2.6 2.6 0 0 1 33.4 40H14.6A2.6 2.6 0 0 1 12 37.4Z"/>'
                   '<path d="M27.6 10.2v7.9h8.1"/><path d="M17.6 24.4h12.8M17.6 29.4h12.8M17.6 34.4h7.6"/>'),
    "camera": ("相机", '<path d="M9.6 18.4a3 3 0 0 1 3-3h3.9l2.2-3.1h10.6l2.2 3.1h3.9a3 3 0 0 1 3 3v14.4a3 3 0 0 1-3 3H12.6a3 3 0 0 1-3-3Z"/>'
                     '<circle cx="24" cy="25.4" r="5.9"/><circle cx="24" cy="25.4" r="2.1" stroke-opacity=".55"/>'),
    "photos": ("照片", '<rect x="9.6" y="11.6" width="28.8" height="24.8" rx="3.6"/>'
                     '<circle cx="17.8" cy="19.6" r="2.7"/>'
                     '<path d="M12 33.4l7.6-8.2 5.4 5.9 4.6-4.1 6.4 6.4"/>'),
    "media": ("多媒体", '<circle cx="24" cy="24" r="13"/><path d="M20.6 18.2l9.2 5.8-9.2 5.8Z"/>'),
    "tips": ("提示", '<path d="M24 9.8a9.2 9.2 0 0 0-5.3 16.7c1.2.9 1.9 2.2 1.9 3.7v.6h6.8v-.6c0-1.5.7-2.8 1.9-3.7A9.2 9.2 0 0 0 24 9.8Z"/>'
                   '<path d="M19.6 33.6h8.8M21.4 37.6h5.2"/>'),
    "weather": ("天气", '<circle cx="30.6" cy="15.2" r="4.2"/>'
                     '<path d="M30.6 7.2v1.8M30.6 21.4v1.8M38.6 15.2h-1.8M23.6 15.2h-1.8'
                     'M36.4 9.4l-1.3 1.3M25.1 21.1l-1.3 1.3" stroke-opacity=".8"/>'
                     '<path d="M14.6 36.6h14.2a5.1 5.1 0 0 0 .7-10.1 7.3 7.3 0 0 0-13.8-1.4 5.2 5.2 0 0 0-1.1 11.5Z"/>'),
    "Taskmgr": ("任务管理器", '<rect x="9.6" y="11.6" width="28.8" height="24.8" rx="3.6"/>'
                           '<path d="M17 30v-5.4M24 30V18.4M31 30v-8.2"/>'),
    "developer_center": ("开发者中心", '<path d="M18.4 18l-6.2 6 6.2 6M29.6 18l6.2 6-6.2 6M27 15.2l-6 17.6"/>'),
    "created_app": ("新建应用", '<rect x="10.6" y="10.6" width="26.8" height="26.8" rx="6"/>'
                            '<path d="M24 17.4v13.2M17.4 24h13.2"/>'),
    "app_gallery": ("应用库", '<rect x="10.6" y="10.6" width="11" height="11" rx="3"/>'
                          '<rect x="26.4" y="10.6" width="11" height="11" rx="3"/>'
                          '<rect x="10.6" y="26.4" width="11" height="11" rx="3"/>'
                          '<rect x="26.4" y="26.4" width="11" height="11" rx="3"/>'),
    "App_package": ("应用包", '<path d="M24 9.4l13 6.9v15.4l-13 6.9-13-6.9V16.3Z"/>'
                          '<path d="M11.2 16.4l12.8 6.9 12.8-6.9M24 23.3v15.2" stroke-opacity=".85"/>'),
    "app_error": ("应用异常", '<path d="M24 10.6l14.6 25.6H9.4Z"/><path d="M24 19.8v8.2M24 32.4h.01"/>'),
    "wechat": ("即时通讯", '<path d="M11.6 15.4A5.8 5.8 0 0 1 17.4 9.6h13.2a5.8 5.8 0 0 1 5.8 5.8v7.6a5.8 5.8 0 0 1-5.8 5.8h-8.4l-6.2 5.2v-5.5a5.8 5.8 0 0 1-4.4-5.6Z"/>'
                        '<path d="M18.4 18.4h.01M24 18.4h.01M29.6 18.4h.01"/>'),
    "qiu-fs": ("QIU 文件", '<path d="M11.6 15.6h6.6l2.6 3.1h15.6a2.4 2.4 0 0 1 2.4 2.4v13.5a2.4 2.4 0 0 1-2.4 2.4H14a2.4 2.4 0 0 1-2.4-2.4Z"/>'
                            '<path d="M16.4 25.4h15.2M16.4 29.8h9.6" stroke-opacity=".55"/>'),
    "qiu-safe": ("QIU Safe", '<path d="M24 8.6l12.4 4.6v10.4c0 7.4-5 13.4-12.4 15.8C15.6 37 10.6 31 10.6 23.6V13.2Z"/>'
                             '<path d="M18.6 23.6l3.7 3.8 7.4-7.7"/>'),
}

# 品牌 logo：量子轨道环设计（内环 + 中心点 + 两段对称外弧）
LOGO_BODY = (
    '<circle cx="32" cy="32" r="10.8" fill="none" stroke="#38BDF8" stroke-width="3.4"/>'
    '<circle cx="32" cy="32" r="3.2" fill="#38BDF8"/>'
    '<path d="M32 7.4a24.6 24.6 0 0 1 24.6 24.6" fill="none" stroke="#38BDF8" '
    'stroke-width="1.8" stroke-opacity=".45"/>'
    '<path d="M32 56.6A24.6 24.6 0 0 1 7.4 32" fill="none" stroke="#38BDF8" '
    'stroke-width="1.8" stroke-opacity=".45"/>'
)
LOGO_FILLED = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64" role="img" aria-label="QIUOS">'
    '<rect x="2" y="2" width="60" height="60" rx="16" fill="#0B1220"/>'
    f'{LOGO_BODY}</svg>'
)
LOGO_TRANSPARENT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64" role="img" aria-label="QIUOS">'
    f'{LOGO_BODY}</svg>'
)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    count = 0
    for name, (label, body) in ICONS.items():
        svg = HEAD.format(label=label, s=STROKE, body=body)
        (OUT / f"{name}.svg").write_text(svg, encoding="utf-8")
        count += 1
    (OUT / "qiuos-logo.svg").write_text(LOGO_FILLED, encoding="utf-8")
    (OUT / "qiuos-logo-dark.svg").write_text(LOGO_TRANSPARENT, encoding="utf-8")
    count += 2
    print(f"已生成 {count} 个 SVG -> {OUT}")
    for f in sorted(os.listdir(OUT)):
        print("  ", f, (OUT / f).stat().st_size, "B")


if __name__ == "__main__":
    main()
