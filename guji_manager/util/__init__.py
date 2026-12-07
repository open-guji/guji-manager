"""包内共用的小工具（2026-12-07 架构整理第 4 步）：只放与业务无关、多处逐字重复的 helper。

- ``vcs``：调 git（``git()``，环境加固同 ``jobs/safe_checkout``）
- ``hashing``：sha256（字节／文件分块）
- ``jsonio``：json／jsonl／tsv 读写，原子写
- ``geom``：框的交并比（``iou_xyxy``／``iou_xywh``，两种框口径分开叫，别再同名互相覆盖）

这里不 import 包内其它模块（只用标准库），谁都能用、不进 import 环。
"""
