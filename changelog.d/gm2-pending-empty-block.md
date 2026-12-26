### Fixed
- `swap book-text`：读到的待审条目是 0 条（多半没 `db pull` 条目文件）时不再只写一行提示，改为拦下（problems），干跑与实推数不再对不上（三国志01:33 干跑 □→字 3、实推填了 11 格待审首选字）；确无待审条目的册用 `GUJI_SWAP_PENDING_EMPTY_OK=理由` 放行。
