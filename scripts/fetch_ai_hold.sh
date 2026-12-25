#!/bin/bash
# 运行时从 manager dev 取放行／不落名单，盖掉检出里的同名文件（GM4 12-24，协调者同意）：dev 上 GM3 一登记，下一轮就生效，不必换分支。
# 规则同停落名单：取不到、文件为空、行数比检出里的副本少一成以上，一律 exit 1（步骤失败＝这一轮不落，下一轮重取），不许用旧表继续落。
# 用法：GH_TOKEN=… bash fetch_ai_hold.sh <manager 检出目录>
root="${1:?manager 检出目录}"; d="$root/tools/dianjiao/ai_hold"
repo=open-guji/guji-manager
sha=$(gh api "repos/$repo/commits/dev" --jq .sha 2>/dev/null) && [ -n "$sha" ] || { echo "[fetch_ai_hold] 取不到 dev 提交号，这一轮不落"; exit 1; }
tmp=$(mktemp -d)
gh api "repos/$repo/contents/tools/dianjiao/ai_hold/删行已核.txt?ref=$sha" -H "Accept: application/vnd.github.raw" > "$tmp/删行已核.txt" 2>/dev/null || : > "$tmp/删行已核.txt"
for f in AI不落格.tsv 不落人裁格.tsv 暂不落AI批次.tsv 已复核批.tsv 不进字形库批名.txt 撤放行格.tsv 暂缓册.tsv 夹注格AI暂停.txt; do
  gh api "repos/$repo/contents/tools/dianjiao/ai_hold/$f?ref=$sha" -H "Accept: application/vnd.github.raw" > "$tmp/$f" 2>/dev/null && [ -s "$tmp/$f" ] || { echo "[fetch_ai_hold] 取不到或为空：$f，这一轮不落"; exit 1; }
  # 删行闸（GM4 12-25，协调者定）：看最近 5 次提交的删行，细则见 ai_hold_guard.py；掉一半以上整轮不落，掉一成以上的被删行本轮照旧挡着
  python3 "$(dirname "$0")/ai_hold_guard.py" "$repo" "$f" "$tmp/$f" "$tmp/删行已核.txt" || exit 1
done
# 夹注格 AI 放行批名单（0.8.160 后 GM2 12-25 ff26a8a8 登 R-sanshi-jz-1225-b01）：检出里没有这份就取；取不到当没有（不放行）
f=夹注格AI放行批.txt
gh api "repos/$repo/contents/tools/dianjiao/ai_hold/$f?ref=$sha" -H "Accept: application/vnd.github.raw" > "$tmp/$f" 2>/dev/null && [ -s "$tmp/$f" ] || { rm -f "$tmp/$f"; echo "[fetch_ai_hold] 取不到 $f（当没有）"; }
rm -f "$tmp/删行已核.txt"
for f in "$tmp"/*; do cp "$f" "$d/$(basename "$f")"; done
if [ "${GUJI_AI_PAUSE:-}" = "1" ]; then        # AI 批暂停自动落（GM3/协调者 12-24 21:18Z：「库首位＝书文现字」闸做好前）：只清本轮检出副本里的已复核批登记（保留注释），dev 上的表不动；人裁照落
  grep '^#' "$d/已复核批.tsv" > "$tmp/rev.hdr" && cp "$tmp/rev.hdr" "$d/已复核批.tsv"
  echo "[fetch_ai_hold] GUJI_AI_PAUSE=1：本轮已复核批登记清空（只此一份检出副本），AI 批不自动落"
fi
echo "[fetch_ai_hold] 已用 dev $sha 的 6 张表盖掉检出副本"
rm -rf "$tmp"; exit 0
