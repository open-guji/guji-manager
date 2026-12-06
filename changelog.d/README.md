# changelog.d：每个 PR 一个 CHANGELOG 片段

动代码的 PR 不再直接改 `CHANGELOG.md`（避免各线同改「未发版」一节反复冲突、合回 dev 丢行），改成在本目录加一个文件：

    changelog.d/<PR号>.md        （PR 号还没有就先用分支名，如 gm2-check-u-vol.md）

内容就是原来要写在「未发版」下的那一行或几行，格式不变，例：

    - PATCH（12-06，GM2）：`guji uid check-u` 加册名并存／悬空提示（只报不计入退出码）。

发版人切 rc 时跑 `python3 scripts/changelog_collect.py --write`：把本目录所有片段（按文件名排序）并进 `CHANGELOG.md` 的 `## [未发版]` 一节、删掉片段文件，然后照 doc/版本号规矩.md 第 3 步把该节改成 `## [X.Y.Z] - 测试中`。不带 `--write` 只预览。
旧的直接写在 `## [未发版]` 下的行继续有效，下次发版时一并保留。
