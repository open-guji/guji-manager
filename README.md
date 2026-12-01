# cv 发版护栏自动化状态

由 guji-manager `scripts/cv_guard_auto.py`（Actions `cv-guard-auto.yml`）写，别手改 state.json。

- `rounds/<版本>/`：护栏清单、总表初稿（末尾有自动判定）、逐单判定、升基线结果
- `known.json`：已知不过清单；`no_promote.json`：已知不升清单（CV0 维护，各项 {bench, book, status, cls, rcls, why}）
