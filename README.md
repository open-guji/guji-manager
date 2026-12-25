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
- 分支：**不开 PR，直接 commit 推 `dev`**（12-08 sheldon 定）；发版从 dev 切 `rc/vX.Y.Z`，测完 merge 进 `main` 打 tag。main 只接发版。推送前跑 `python scripts/check_rc_target.py <目标分支>`；**推 manager dev 前必须过 import 环检查**（几秒）：`python -m pytest tests/test_import_cycles.py -q`，新克隆的仓库跑一次 `bash scripts/install_pre_push.sh` 装成 pre-push 钩子自动跑（12-25 一天三次新旧模块互相 import 让 dev 变红，连累所有 cv PR 的检查）。新模块别在顶层或函数里 import 会反过来 import 自己的老模块，要么下沉到被依赖的一边，要么注入、晚绑定

## 安装

manager 不把 open-guji-cv 声明成依赖，两个包分开装：

```bash
pip install --no-deps guji_manager-<版本>-py3-none-any.whl    # manager，Release 附件
python install_release.py <cv 版本，不带 v>                    # cv，脚本在 cv 的 Release 附件里
guji-manager check                                             # 核对契约
```

> **落书文、标 main、入字形库、收单：一律用检出目录装的 manager**（`git clone` 后 `pip install -e .`，切到要用的 tag 或 dev）。**不要用 Release 附件 wheel、`git+https`，也不要用没更新的云端 seed（`/opt/guji-manager-seed`，版本可能很旧）**：这些里没有 `tools/dianjiao/` 下的名单（暂不落AI批次、AI不落格、停落名单、不进字形库批名、canon_hold、carve_pairs 等），旧版读不到就当空表，拦截等于没开（12-25 查出）。0.8.148 起读不到名单会拒落／拒入库（`ai_hold_dir`：缺省联网取 dev 的最新名单，取不到才用本机检出，都没有就拒；`GUJI_AI_HOLD_TABLES=local` 只用本机）。自检：`python -c "import guji_manager,os;print(guji_manager.__file__, os.path.isdir(os.path.join(os.path.dirname(guji_manager.__file__),'..','tools','dianjiao','ai_hold')))"`，路径要在检出目录下、后面要是 True。

为什么分开装、装完还要取的模型／字体／语料、多版本 cv 怎么并存、`check` 的返回值，见 Wiki [安装与环境](https://github.com/open-guji/guji-manager/wiki/安装与环境)（源文件 [wiki/安装与环境.md](wiki/安装与环境.md)）。

## 开发

```
pip install -e <open-guji-cv 检出>[dev] && pip install -e ".[dev]" && pytest -s -n auto
```

`tests/from_cv/` 是第四批起从 cv `tests/` 搬来的测试，借 cv 仓的 `tests/conftest.py`（环境隔离、`ws` 等夹具）、`tests/helpers.py`
和冻结数据，所以 cv 要**可编辑安装**；不是的话这个目录整个跳过（有提示）。CI 把 cv dev 检出在 `_cv/` 再装。
