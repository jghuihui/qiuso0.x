#!/usr/bin/env python3
"""把 qiu-cloud 站点的版本信息从 OLD 同步到 NEW（默认 0.1.7 -> 0.2.0）。

用法：
    python3 sync_site_version.py [OLD] [NEW] [ROOT]

ROOT 默认指向构建树 /workspace/QIUOS/qiu-cloud。
build_iso.sh 会在打包时自动重写 update.json / download.html 的哈希与大小；
本脚本只负责版本字符串，可在需要批量同步站点文案时单独运行。
"""
import re
import pathlib
import sys

OLD = sys.argv[1] if len(sys.argv) > 1 else '0.1.7'
NEW = sys.argv[2] if len(sys.argv) > 2 else '0.2.0'
ROOT = pathlib.Path(sys.argv[3] if len(sys.argv) > 3 else '/workspace/QIUOS/qiu-cloud')


def sub(path, pairs, regex=False):
    p = ROOT / path
    if not p.exists():
        print('skip (missing)', path)
        return
    s = p.read_text(encoding='utf-8')
    orig = s
    for a, b in pairs:
        s = re.sub(a, b, s) if regex else s.replace(a, b)
    if s != orig:
        p.write_text(s, encoding='utf-8')
        print('updated', path)
    else:
        print('unchanged', path)


common = [
    (f'QIUOS-{OLD}.iso', f'QIUOS-{NEW}.iso'),
    (f'QIUOS {OLD}', f'QIUOS {NEW}'),
    (f'v{OLD}', f'v{NEW}'),
    (f'>{OLD}<', f'>{NEW}<'),
]

for name in ('public/download.html', 'public/console.html', 'public/index.html',
             'os/index.html', 'server.js', 'public/update.json'):
    sub(name, common)

print('done')
