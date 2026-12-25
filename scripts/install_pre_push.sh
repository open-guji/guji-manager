#!/usr/bin/env bash
# 装 manager 的 pre-push 钩子：推送前自动跑 import 环检查（几秒）。新克隆的仓库跑一次：bash scripts/install_pre_push.sh
# 背景：12-25 一天内三次「新模块和老模块互相 import」让 dev 的 test_import_cycles 变红，连累所有 cv PR 的检查。
set -e
root="$(git rev-parse --show-toplevel)"
hook="$root/.git/hooks/pre-push"
cat > "$hook" <<'H'
#!/usr/bin/env bash
# manager pre-push：import 环检查（几秒）。失败就别推：先想下沉／注入／晚绑定，实在要加才改 tests/test_import_cycles.py 的白名单。
cd "$(git rev-parse --show-toplevel)"
python3 -m pytest tests/test_import_cycles.py -q -x || { echo "✗ import 环检查没过，已拦下这次推送（跳过：git push --no-verify，不建议）"; exit 1; }
H
chmod +x "$hook"
echo "已装 $hook"
