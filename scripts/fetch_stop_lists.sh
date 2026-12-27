#!/bin/bash
# 运行时从 manager dev 取停落名单三个文件（GM4 12-24，GM2 同意）：名单更新不必再发版换 tag。
# 用法：GH_TOKEN=… bash fetch_stop_lists.sh <目标目录>；成功后调用方把 GUJI_LAND_STOP_DIR 指到该目录。
# 名单文件取不到不报错退出（保持接力链不断），只是少文件；账校准登记表.tsv 取不到也只是缺文件（读不到＝登记过的书全部不落，见文末）——land_stop 读到缺文件、0 行、表头不对、行数比包内副本少一成以上，四本一律整本不落。
dir="${1:?目标目录}"; mkdir -p "$dir"; rm -f "$dir"/*.tsv "$dir/.source"
repo=open-guji/guji-manager
sha=$(gh api "repos/$repo/commits/dev" --jq .sha 2>/dev/null) || sha=""
[ -n "$sha" ] || { echo "[fetch_stop_lists] 取不到 dev 提交号，名单不取（四本整本不落）"; exit 0; }
for f in 停落名单-页.tsv 停落名单-u.tsv 框几何不同页.tsv 换图待核.tsv 账校准登记表.tsv; do
  gh api "repos/$repo/contents/tools/dianjiao/ai_hold/$f?ref=$sha" -H "Accept: application/vnd.github.raw" > "$dir/$f.tmp" 2>/dev/null \
    && [ -s "$dir/$f.tmp" ] && mv "$dir/$f.tmp" "$dir/$f" || { rm -f "$dir/$f.tmp"; echo "[fetch_stop_lists] 取不到 $f"; }
done
# 删行闸（GM4 12-25，GM2 审）：同 fetch_ai_hold.sh，停落名单页／u 被删行本轮照旧挡着；取不到基线／掉一半以上＝删掉该文件（四本整本不落，不放过去）
gh api "repos/$repo/contents/tools/dianjiao/ai_hold/删行已核.txt?ref=$sha" -H "Accept: application/vnd.github.raw" > "$dir/.verified" 2>/dev/null || : > "$dir/.verified"
for f in 停落名单-页.tsv 停落名单-u.tsv 框几何不同页.tsv 账校准登记表.tsv; do
  [ -f "$dir/$f" ] || continue
  python3 "$(dirname "$0")/ai_hold_guard.py" "$repo" "$f" "$dir/$f" "$dir/.verified" || { rm -f "$dir/$f"; echo "[fetch_stop_lists] $f 删行闸不放行，已删除该文件（四本整本不落）"; }
done
# AI 单格放行表（0.8.160 起 land_stop.cell_ai_rows 读 GUJI_LAND_STOP_DIR 下的它；GM3/CV0 12-25，夹注首批 b01 6 格）：取不到就当没有（该表缺＝一格都不放，不影响别的名单）
f=AI单格放行.tsv
gh api "repos/$repo/contents/tools/dianjiao/ai_hold/$f?ref=$sha" -H "Accept: application/vnd.github.raw" > "$dir/$f.tmp" 2>/dev/null && [ -s "$dir/$f.tmp" ] && mv "$dir/$f.tmp" "$dir/$f" || { rm -f "$dir/$f.tmp"; echo "[fetch_stop_lists] 取不到 $f（AI 单格一格都不放）"; }
echo "guji-manager dev $sha $(date -u +%FT%TZ)" > "$dir/.source"
echo "[fetch_stop_lists] 取自 dev $sha：$(ls "$dir" | tr '\n' ' ')"
# 账校准登记表（0.8.197 起 list 模式读不到它＝登记过的书全部不落）：取不到、被删行闸删掉或是空文件时只打印、保持缺文件（开头已删掉上一轮的旧文件，不会读到旧名单）；不非零退出（GM2 12-27 定，取代先前「非零退出」）
[ -s "$dir/账校准登记表.tsv" ] || { rm -f "$dir/账校准登记表.tsv"; echo "[fetch_stop_lists] ✗ 账校准登记表.tsv 取不到或为空：保持缺文件（list 模式登记过的书整册不落）"; }
exit 0
