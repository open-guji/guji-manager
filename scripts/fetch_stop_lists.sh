#!/bin/bash
# 运行时从 manager dev 取停落名单三个文件（GM4 12-24，GM2 同意）：名单更新不必再发版换 tag。
# 用法：GH_TOKEN=… bash fetch_stop_lists.sh <目标目录>；成功后调用方把 GUJI_LAND_STOP_DIR 指到该目录。
# 任何一步取不到都不报错退出（保持接力链不断），只是少文件——land_stop 读到缺文件、0 行、表头不对、行数比包内副本少一成以上，四本一律整本不落。
dir="${1:?目标目录}"; mkdir -p "$dir"; rm -f "$dir"/*.tsv "$dir/.source"
repo=open-guji/guji-manager
sha=$(gh api "repos/$repo/commits/dev" --jq .sha 2>/dev/null) || sha=""
[ -n "$sha" ] || { echo "[fetch_stop_lists] 取不到 dev 提交号，名单不取（四本整本不落）"; exit 0; }
for f in 停落名单-页.tsv 停落名单-u.tsv 框几何不同页.tsv 换图待核.tsv; do
  gh api "repos/$repo/contents/tools/dianjiao/ai_hold/$f?ref=$sha" -H "Accept: application/vnd.github.raw" > "$dir/$f.tmp" 2>/dev/null \
    && [ -s "$dir/$f.tmp" ] && mv "$dir/$f.tmp" "$dir/$f" || { rm -f "$dir/$f.tmp"; echo "[fetch_stop_lists] 取不到 $f"; }
done
# 删行闸（GM4 12-25，GM2 审）：同 fetch_ai_hold.sh，停落名单页／u 被删行本轮照旧挡着；取不到基线／掉一半以上＝删掉该文件（四本整本不落，不放过去）
gh api "repos/$repo/contents/tools/dianjiao/ai_hold/删行已核.txt?ref=$sha" -H "Accept: application/vnd.github.raw" > "$dir/.verified" 2>/dev/null || : > "$dir/.verified"
for f in 停落名单-页.tsv 停落名单-u.tsv 框几何不同页.tsv; do
  [ -f "$dir/$f" ] || continue
  python3 "$(dirname "$0")/ai_hold_guard.py" "$repo" "$f" "$dir/$f" "$dir/.verified" || { rm -f "$dir/$f"; echo "[fetch_stop_lists] $f 删行闸不放行，已删除该文件（四本整本不落）"; }
done
# 12-25 GM4 查出：0.8.141–150 的 land_stop 在 list 模式只读检出里的 tools/dianjiao/ai_hold，并不读 GUJI_LAND_STOP_DIR，
# 所以 dev 上 tag 之后加的名单行（三国志 6:112／7:185、后汉书换图页、汉书 26 页…）一直没生效。这里把取到的名单盖到本检出的同名文件上；
# 页／u 名单被删行闸删除＝同时删检出副本（缺文件＝四本整本不落，同原语义）。换图待核.tsv 取不到＝不盖（检出里的副本仍在，land_stop 缺文件不报错）。
co="$(dirname "$0")/../tools/dianjiao/ai_hold"
if [ -d "$co" ]; then
  for f in 停落名单-页.tsv 停落名单-u.tsv 换图待核.tsv; do      # 框几何不同页是放行表，不盖（盖了会放开检出里原挡着的格）
    if [ -f "$dir/$f" ]; then cp "$dir/$f" "$co/$f"
    elif [ "$f" = 停落名单-页.tsv ] || [ "$f" = 停落名单-u.tsv ]; then rm -f "$co/$f"; fi
  done
fi
echo "guji-manager dev $sha $(date -u +%FT%TZ)" > "$dir/.source"
echo "[fetch_stop_lists] 取自 dev $sha：$(ls "$dir" | tr '\n' ' ')"
exit 0
