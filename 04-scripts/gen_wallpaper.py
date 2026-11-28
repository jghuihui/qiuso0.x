#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 QIUOS「暗夜极简」壁纸：近黑底 + 柔和冷光 bloom + 细腻颗粒。"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 2560, 1440
BASE = (8, 11, 17)


def radial(cx, cy, radius, color, strength, power=2.2):
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(layer)
    steps = 40
    for i in range(steps, 0, -1):
        r = radius * i / steps
        a = strength * (1 - i / steps) ** power
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  fill=(int(color[0] * a), int(color[1] * a), int(color[2] * a)))
    return layer.filter(ImageFilter.GaussianBlur(radius * 0.3))


img = np.zeros((H, W, 3), dtype=np.float32)
img[:, :] = BASE

# 主光：右上偏冷蓝，低调铺开
img += np.asarray(radial(int(W * 0.84), int(H * 0.10), 1700, (34, 112, 186), 0.62), dtype=np.float32)
# 次光：左下深蓝，压住画面重心
img += np.asarray(radial(int(W * 0.04), int(H * 1.02), 1550, (20, 64, 124), 0.52), dtype=np.float32)
# 微高光：右上角一点点呼吸感
img += np.asarray(radial(int(W * 0.92), int(H * 0.02), 560, (120, 200, 255), 0.22), dtype=np.float32)

# 暗角
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
nx = (xx - W / 2) / (W / 2)
ny = (yy - H / 2) / (H / 2)
vig = np.clip(1.0 - 0.26 * (nx ** 2 + ny ** 2) ** 0.9, 0.58, 1.0)
img *= vig[..., None]

# 细腻颗粒，避免大面积暗部出现色带
rng = np.random.default_rng(20261127)
grain = rng.normal(0, 2.1, (H, W, 1)).astype(np.float32)
img = np.clip(img + grain, 0, 255)

out = Image.fromarray(img.astype(np.uint8), "RGB")
out.save("/workspace/QIUOS/desktop/FluentOS-On-Web/Theme/Picture/qiu-night.png", optimize=True)
out.resize((1280, 720), Image.LANCZOS).save(
    "/workspace/QIUOS/desktop/FluentOS-On-Web/Theme/Preload/OOBE/wallpapers/qiu-night.jpg",
    quality=92, optimize=True)
out.resize((1100, 619), Image.LANCZOS).save("/tmp/shots/wall-preview.png")
print("done", out.size)
