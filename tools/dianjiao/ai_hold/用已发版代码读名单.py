#!/usr/bin/env python3
"""推停落名单前先跑：用最新已发版 tag（缺省取最大的 vX.Y.Z）里的 land_stop.py 读 dev 的两张名单，读不出就别推。
用法：python3 tools/dianjiao/ai_hold/用已发版代码读名单.py [tag]"""
import subprocess, sys, tempfile, importlib.util, os
repo = subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], text=True).strip()
tags = subprocess.check_output(['git', '-C', repo, 'tag', '--list', 'v*'], text=True).split()
key = lambda t: tuple(int(x) for x in t[1:].split('.'))
tag = sys.argv[1] if len(sys.argv) > 1 else max(tags, key=key)
src = subprocess.check_output(['git', '-C', repo, 'show', f'{tag}:guji_manager/land_stop.py'], text=True)
d = tempfile.mkdtemp(); p = os.path.join(d, 'land_stop_old.py'); open(p, 'w', encoding='utf-8').write(src.replace('Path(__file__).resolve().parent.parent', f'Path({repo!r})'))
spec = importlib.util.spec_from_file_location('land_stop_old', p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
os.environ['GUJI_LAND_STOP'] = 'list'
pages, us, err = m.load()
print(f'{tag}：页 {len(pages)}，u {len(us)}，错误 {err}')
sys.exit(1 if err else 0)
