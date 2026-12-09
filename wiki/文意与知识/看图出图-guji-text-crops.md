# 看图出图：`guji text crops`

给「3b 看图」与人标出图用的统一入口：拿一张（册, u）清单，出单字图、拼图和对照表。装包后即可用（代码在包内 `guji_manager/text_crops.py`，12-06 起不再依赖源码仓的 `tools/`）。

## 用法

```
guji text crops 清单.tsv -o 输出目录 --ws siku-zongmu [--per-sheet 18] [--cols 8] [--pad 48] [--ext 4] [--dry-run]
```

- 清单 tsv 表头须有 `册`、`u` 两列（别名 vol／book、U），其余列原样带进 `items.tsv`。
- 先 `--dry-run` 对账：u 换成现行同格 key，退役（并走／没了）的剔出，不取包不出图。
- 需要：`open_guji_cv`、cv2、中心库令牌与 `NEON_DATABASE_URL`（密钥仓导出）；工作区用 `-w`／`GUJI_WORKSPACE`，都没有就按 `--ws` 临时造；产物包与页图缓存在 `GM3_CACHE`（缺省 `/tmp/gm3_cache`）。

## 输出

| 文件 | 内容 |
|---|---|
| `crops/<册>-u<u>.png` | 单字图：目标字框红框（外扩 4px）、同列上下各带一邻格、页图 1 倍 |
| `拼图.png`；加 `--per-sheet N` 则 `拼图-01.png`… | 单字图按清单顺序铺网格，序号对 `items.tsv`「拼图序」，「拼图页」写在哪张 |
| `items.tsv` | 清单各列＋key、页、机器首选、ref、页图 sha、bbox、裁图、拼图序、拼图页、字框外墨、自检、备注 |

## 口径

- 取格按「册＋u＋同格 key」，u 是册内号；出图前对当前账本，退役的剔出（备注写明）。
- 画的是字框，不是格框；只在问切分时才另出格框图。
- 「自检」＝字框外一圈墨比例，高＝字被框切，标「疑被框切」的格先别当证据。
- 3b 看图包：每张 18 格（`--per-sheet 18`）逐格标记；AI 看图得出的真值只算 level=ai，不算人金标。
- 用法经验、踩坑见 guji-agent 的 3-文意与知识「看图出图」一节。
