#!/bin/bash
# 运行时从 manager dev 取放行／不落名单，盖掉检出里的同名文件（GM4 12-24，协调者同意）：dev 上 GM3 一登记，下一轮就生效，不必换分支。
# 规则同停落名单：取不到、文件为空、行数比检出里的副本少一成以上，一律 exit 1（步骤失败＝这一轮不落，下一轮重取），不许用旧表继续落。
# 用法：GH_TOKEN=… bash fetch_ai_hold.sh <manager 检出目录>
root="${1:?manager 检出目录}"; d="$root/tools/dianjiao/ai_hold"
repo=open-guji/guji-manager
sha=$(gh api "repos/$repo/commits/dev" --jq .sha 2>/dev/null) && [ -n "$sha" ] || { echo "[fetch_ai_hold] 取不到 dev 提交号，这一轮不落"; exit 1; }
tmp=$(mktemp -d)
for f in AI不落格.tsv 不落人裁格.tsv 暂不落AI批次.tsv 已复核批.tsv 不进字形库批名.txt 撤放行格.tsv; do
  gh api "repos/$repo/contents/tools/dianjiao/ai_hold/$f?ref=$sha" -H "Accept: application/vnd.github.raw" > "$tmp/$f" 2>/dev/null && [ -s "$tmp/$f" ] || { echo "[fetch_ai_hold] 取不到或为空：$f，这一轮不落"; exit 1; }
  # 行数闸的基线（GM4 12-25，协调者要长久办法）：不再用 tag 里固定的副本（有人正常删行就会拦住每一轮），改用「dev 上该文件上一版」：
  # 只有最新一次提交一下子少掉一半以上（且原来 >10 行）才拦——那是误删／截断的样子；正常删几行、逐步删不拦。取不到上一版就退回旧办法（和检出副本比）。
  new=$(wc -l < "$tmp/$f"); old=""
  prev=$(gh api "repos/$repo/commits?sha=$sha&path=tools/dianjiao/ai_hold/$f&per_page=2" --jq '.[1].sha // empty' 2>/dev/null)
  if [ -n "$prev" ]; then old=$(gh api "repos/$repo/contents/tools/dianjiao/ai_hold/$f?ref=$prev" -H "Accept: application/vnd.github.raw" 2>/dev/null | wc -l); fi
  [ -n "$old" ] && [ "$old" -gt 0 ] || old=$(wc -l < "$d/$f" 2>/dev/null || echo 0)
  if [ "$old" -gt 10 ] && [ $((new*2)) -lt $old ]; then echo "[fetch_ai_hold] $f 最新一次提交让行数掉了一半以上（$old→$new），疑误删／截断，这一轮不落，等人确认"; exit 1; fi
done
for f in "$tmp"/*; do cp "$f" "$d/$(basename "$f")"; done
if [ "${GUJI_AI_PAUSE:-}" = "1" ]; then        # AI 批暂停自动落（GM3/协调者 12-24 21:18Z：「库首位＝书文现字」闸做好前）：只清本轮检出副本里的已复核批登记（保留注释），dev 上的表不动；人裁照落
  grep '^#' "$d/已复核批.tsv" > "$tmp/rev.hdr" && cp "$tmp/rev.hdr" "$d/已复核批.tsv"
  echo "[fetch_ai_hold] GUJI_AI_PAUSE=1：本轮已复核批登记清空（只此一份检出副本），AI 批不自动落"
fi
echo "[fetch_ai_hold] 已用 dev $sha 的 6 张表盖掉检出副本"
rm -rf "$tmp"; exit 0
