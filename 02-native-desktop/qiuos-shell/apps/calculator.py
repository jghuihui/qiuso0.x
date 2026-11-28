"""QIUOS 原生计算器 · 原生 GTK 控件，真实计算。"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

def create_window(shell):
    win = Gtk.Window(title="计算器 · QIUOS")
    win.set_default_size(300, 390)
    win.set_resizable(False)
    win.set_name("qiu-win")
    v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    v.set_border_width(12)
    win.add(v)
    entry = Gtk.Entry()
    entry.set_text("0")
    entry.set_xalign(1)
    entry.set_name("qiu-entry")
    v.pack_start(entry, False, False, 0)
    grid = Gtk.Grid()
    grid.set_row_spacing(5); grid.set_column_spacing(5)
    v.pack_start(grid, True, True, 0)
    keys = [("C",0,0),("(",0,1),(")",0,2),("/",0,3),
            ("7",1,0),("8",1,1),("9",1,2),("*",1,3),
            ("4",2,0),("5",2,1),("6",2,2),("-",2,3),
            ("1",3,0),("2",3,1),("3",3,2),("+",3,3),
            ("0",4,0),(".",4,1),("=",4,2),("⌫",4,3)]
    def press(btn, key):
        cur = entry.get_text()
        if key == "C":
            entry.set_text("0")
        elif key == "⌫":
            entry.set_text(cur[:-1] or "0")
        elif key == "=":
            try:
                expr = cur.replace("×", "*").replace("÷", "/")
                if not all(c in "0123456789+-*/(). " for c in expr):
                    raise ValueError("非法字符")
                result = eval(expr, {"__builtins__": {}}, {})
                entry.set_text(str(round(result, 10)))
            except Exception as e:
                entry.set_text("错误")
        else:
            entry.set_text(key if cur in ("0", "错误") else cur + key)
    for key, row, col in keys:
        b = Gtk.Button(label=key)
        b.set_name("qiu-btn")
        b.connect("clicked", press, key)
        grid.attach(b, col, row, 1, 1)
    return win
