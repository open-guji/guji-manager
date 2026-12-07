# guji-manager

古籍 pipeline 的 **manager**：新建工作区、原图登记／取图、打包上传中心库、R2、任务库等一切与外界的交互。
识别算法（切分、识别、定字）不在这里，在 [open-guji-cv](https://github.com/open-guji/open-guji-cv)（**pipeline**）。

分界线：凡会影响最终识别产物字节的在 pipeline，其余在这里。所以改这个仓**不需要给 pipeline 发版**，也不会让任何一册的产物过期。

- 文档：[doc/](doc/README.md)（规格与事实，按五步：新书启动、自动化流程、文意与知识、反馈迭代、排版输出）
- Wiki：[介绍与教程](https://github.com/open-guji/guji-manager/wiki)，源文件在 [wiki/](wiki/)，发版合进 main 时自动同步；**每升一次 MINOR 版要整体检查一遍**（见 Wiki「版本与 Wiki 维护」）
- 命令：`guji <步> <命令>`，步是 `start`／`pipeline`／`text`／`feedback`／`output`（2026-11-22 起，不带前缀的老写法照旧能用），见 [命令速查](doc/00-总览/命令速查.md) 与 `guji_manager/steps.py`
- 接口契约：open-guji-cv 仓 `doc/参考/契约.md`；本仓 [COMPAT.md](COMPAT.md) 记每个 manager 版本支持哪些契约
- 调用方式：跑管线经子进程 `guji-cv`（`GUJI_CV_BIN` 指定，缺省 PATH）；manager 的命令作为插件装进 cv 的 `guji`（entry point `guji.commands`／`guji.hooks`／`guji.post_promote`）；要用 cv 的函数一律经门面 `guji_manager/_cv.py`（优先 cv `manager_api`），不直接 import `open_guji_cv` 内部。现状与例外见 [深度清理与架构整理路线](doc/参考/深度清理与架构整理路线.md) 第三节；`tests/test_cv_surface.py` 守着静态 import、`import_module`、`python -c` 代码串与 `_FALLBACK` 私有名四处，存量列在白名单里只许删不许加
- 版本：`vX.Y.Z` tag，规矩同 open-guji-cv，见 [doc/版本号规矩.md](doc/版本号规矩.md)；**不钉到册、不进产物指纹**
- 分支：**PR 一律投 `dev`**；发版从 dev 切 `rc/vX.Y.Z`，测完 merge 进 `main` 打 tag。main 只接发版。合 PR 前跑 `python scripts/check_rc_target.py <目标分支>`

## 安装

manager **不把 open-guji-cv 声明成依赖**（2026-11-28 用户定）：cv 没有上包索引，只有 GitHub Release；各册还按 `cv_version` 钉不同的 cv，写成依赖的话，装或升级 manager 可能换掉册钉的 cv。两个包分开装：

```bash
pip install --no-deps guji_manager-<版本>-py3-none-any.whl    # manager，Release 附件
python install_release.py <cv 版本，不带 v>                    # cv，脚本在 cv 的 Release 附件里
guji-manager check                                             # 核对契约
```

- 模型、字体、语料要在两个包**装进同一个环境后**自己取：`guji model fetch`、`guji font fetch`、`guji corpus fetch`（命令在 manager 里，要 `GUJI_DATA_TOKEN`，可设成读令牌的值）。cv v0.9.16 的 `install_release.py` 经 `python -m open_guji_cv` 调这三条，该入口不载 manager 的命令，所以不论先装哪个，脚本这一步都取不到：它会提示取回不全、装后自检缺 `models/…`、返回 1，这时 wheel、依赖和资源包已经装好，接着跑上面三条。
- **不要只装 cv 的 wheel**：models、config、formats、precleaned 在另外的资源包里，由 `install_release.py` 解开。缺了它们，cv v0.9.16 连 `guji-cv version` 都跑不起来。
- 册钉了 `cv_version` 的，装那一版 cv；不同版本的 cv 各用一个环境，用 `GUJI_CV_BIN` 指定要用的 `guji-cv`（没设或设成空串时找 PATH 上的）。

## 开发

```
pip install -e <open-guji-cv 检出>[dev] && pip install -e ".[dev]" && pytest -s -n auto
```

`tests/from_cv/` 是第四批起从 cv `tests/` 搬来的测试，借 cv 仓的 `tests/conftest.py`（环境隔离、`ws` 等夹具）、`tests/helpers.py`
和冻结数据，所以 cv 要**可编辑安装**；不是的话这个目录整个跳过（有提示）。CI 把 cv dev 检出在 `_cv/` 再装。
