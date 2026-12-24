### 修复
- `guji db push` 推 `config/corpus-pack/pins/<册>.json` 报「读不出 JSON」：`pins_append_only` 读的 `source_files.raw` 是整文件 sha256 指纹不是正文。新增 `workcopy_only.central_file_text`，按 `source_files.tbl` 指的表取正文（`files` 整文件含 R2 原文、`file_chunks` 拼块），取回后核整文件 sha256；取不到或 sha 不符就拒推并写明原因，「只许追加」的检查不放松。`corpus_pin_gaps` 同样改走这个函数（之前读到指纹按空账放过，现在真正核）。纳兰词 01 册真数据只读干跑：追加一行放行，改旧行拒推。
