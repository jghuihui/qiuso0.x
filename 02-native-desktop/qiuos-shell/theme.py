"""QIUOS 原生桌面 · 暗夜极简主题令牌与 SVG 图标工具。"""

# 暗夜极简配色（无渐变 / 1px 分层 / 冷蓝仅激活）
FG = "#E8EEF7"
FG2 = "#98A4B6"
FG3 = "#67717F"
BLUE = "#7FB6F5"
GREEN = "#7FC9A6"
RED = "#F08B8B"
AMBER = "#E0C08F"
BG = "#05070B"
PANEL = "#0B0F16"
PANEL2 = "#0D1219"
LINE = "rgba(255,255,255,0.075)"
LINE2 = "rgba(255,255,255,0.12)"

ICON_DIR = "/opt/qiuos/shell/icons"

# SVG 路径数据（viewBox 24x24，stroke=currentColor 语义；这里用显式颜色）
_ICONS = {
    "start": '<circle cx="12" cy="12" r="8.4"/><circle cx="12" cy="11.4" r="3.5"/><path d="M14.7 14.1L18 17.4"/>',
    "files": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "terminal": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M12.5 15h4"/>',
    "browser": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17"/><path d="M12 3.5c2.4 2.4 3.6 5.4 3.6 8.5s-1.2 6.1-3.6 8.5c-2.4-2.4-3.6-5.4-3.6-8.5S9.6 5.9 12 3.5z"/>',
    "notes": '<path d="M5 4h10l4 4v12H5z"/><path d="M15 4v4h4M8 12h8M8 16h6"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.2M12 18.8V21M3 12h2.2M18.8 12H21M5.6 5.6l1.6 1.6M16.8 16.8l1.6 1.6M18.4 5.6l-1.6 1.6M7.2 16.8l-1.6 1.6"/>',
    "calculator": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 11h2M12 11h2M16 11h.01M8 15h2M12 15h2M16 15h.01"/>',
    "appshop": '<path d="M4 8h16l-1.2 11a2 2 0 0 1-2 1.8H7.2a2 2 0 0 1-2-1.8z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>',
    "photos": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10" r="1.6"/><path d="M21 16l-5-5-6 8"/>',
    "media": '<circle cx="12" cy="12" r="8.5"/><path d="M10 9l6 3-6 3z"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "weather": '<path d="M7 15a4 4 0 0 1 .6-8 5.5 5.5 0 0 1 10.3 1.6A3.4 3.4 0 0 1 17.5 15z"/>',
    "power": '<path d="M12 3v9"/><path d="M7.5 6.2a8 8 0 1 0 9 0"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "file": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "up": '<path d="M5 15l7-7 7 7"/>',
    "edit": '<path d="M4 20h4l10-10-4-4L4 16z"/><path d="M14 6l4 4"/>',
    "delete": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    "new": '<path d="M12 5v14M5 12h14"/>',
    "refresh": '<path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4v4h4"/>',
    "wifi": '<path d="M2 8.5a15 15 0 0 1 20 0M5 12a10 10 0 0 1 14 0M8.5 15.5a5 5 0 0 1 7 0"/><circle cx="12" cy="19" r="1"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.4 8-8 9-4.6-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "gpu": '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="9" cy="12" r="2.4"/><path d="M14 10h4M14 14h4M6 4v2M10 4v2M14 4v2"/>',
    "bluetooth": '<path d="M9 5l6 5.2-6 5.2V5z"/><path d="M15 8.6L9 14M9 9.4l6 5"/>',
    "ethernet": '<rect x="3" y="7" width="18" height="11" rx="2"/><path d="M7 11v3M11 11v3M15 11v3M19 11v3"/>',
    "chip": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M10 10h4v4h-4zM9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
    "install": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 8.5v5.5"/><path d="M9.2 11.2L12 14l2.8-2.8"/><path d="M8 19h8"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7"/>',
    "warning": '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "minimize": '<path d="M5 12h14"/>',
    "maximize": '<rect x="5" y="5" width="14" height="14" rx="1.5"/>',
"code": '<path d="M8 7l-4 5 4 5M16 7l4 5-4 5M13.5 4l-3 16"/>',
"monitor": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/><path d="M7 10l3-3 2 4 2-2 3 3"/>',
}

def svg(name, color=FG, size=24, stroke=1.6):
    """返回 SVG 字符串（QIUOS 全 SVG 图标，无 PNG）。"""
    paths = _ICONS.get(name, _ICONS["info"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'width="{size}" height="{size}" fill="none" stroke="{color}" '
        f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">'
        f'{paths}</svg>'
    )

def icon_pixbuf(name, color=FG, size=24):
    """把 SVG 转成 Gtk 可用的 Pixbuf（通过 GdkPixbuf SVG loader）。"""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
    data = svg(name, color, size).encode("utf-8")
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.set_size(size, size)
    try:
        loader.write(data)
        loader.close()
        return loader.get_pixbuf()
    except Exception:
        # 回退：用 Cairo 画基础图形不现实，返回一个 1x1 透明 pixbuf
        return GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 1, 1)

def svg_file(path):
    """读取磁盘 SVG 文件为字符串。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


# GTK 默认是亮色主题，所有自研窗口共用这份兜底规则，
# 否则 TreeView / ListBox / Entry 会渲染成白块。
GLOBAL_CSS = """
treeview, treeview.view { background-color: transparent; color: #E8EEF7; }
treeview:selected, treeview.view:selected { background-color: rgba(127,182,245,0.20); color: #E8EEF7; }
treeview header button { background-image: none; background-color: #0D1118;
  border: none; border-bottom: 1px solid rgba(255,255,255,0.075); color: #98A4B6; }
list, listbox, list row, listbox row { background-color: transparent; background-image: none; }
list row:hover, listbox row:hover { background-color: rgba(255,255,255,0.04); }
list row:selected, listbox row:selected { background-color: rgba(127,182,245,0.18); }
scrolledwindow, viewport, .view, stack { background-color: transparent; background-image: none; }
entry, spinbutton { background-image: none; background-color: rgba(255,255,255,0.05);
  border: 1px solid rgba(255,255,255,0.10); border-radius: 8px; color: #E8EEF7;
  caret-color: #7FB6F5; }
entry:focus, spinbutton:focus { border-color: rgba(127,182,245,0.55);
  background-color: rgba(127,182,245,0.07); }
entry:disabled { color: #5A6472; }
button { background-image: none; }
button:disabled { color: #4C5563; }
headerbar, .titlebar, .header-bar { background-image: none; background-color: #0D1118;
  color: #E8EEF7; border-bottom: 1px solid rgba(255,255,255,0.075); }
notebook, notebook > header { background-color: transparent; border-color: rgba(255,255,255,0.075); }
notebook tab { background-color: transparent; color: #98A4B6; border: none; padding: 6px 12px; }
notebook tab:checked { color: #E8EEF7; box-shadow: inset 0 -2px 0 #7FB6F5; }
combobox button, combobox button:hover { background-image: none;
  background-color: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.10); color: #E8EEF7; }
textview, textview text { background-color: transparent; color: #E8EEF7; caret-color: #7FB6F5; }
check, radio, label { color: #C8D2E2; }
separator, .separator { background-color: rgba(255,255,255,0.075); }
tooltip, tooltip.background { background-color: #0B0F16; color: #E8EEF7;
  border: 1px solid rgba(255,255,255,0.10); border-radius: 6px; }
progressbar trough { background-color: rgba(255,255,255,0.06); border-radius: 6px; min-height: 8px; }
progressbar progress { background-color: #7FB6F5; border-radius: 6px; min-height: 8px; }
switch { background-color: rgba(255,255,255,0.08); border-radius: 12px; }
switch:checked { background-color: #7FB6F5; }
dialog, messagedialog { background-color: #0B0F16; }
dialog .dialog-action-area button, messagedialog button { background-image: none;
  background-color: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.10);
  color: #E8EEF7; padding: 5px 14px; border-radius: 7px; }
dialog .dialog-action-area button:hover, messagedialog button:hover { background-color: rgba(255,255,255,0.10); }
"""

