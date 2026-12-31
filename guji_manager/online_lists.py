"""标 main 之后自动把这册线上待审条目对到新 main 包（入口点组 `guji.post_promote`，cv `cli_products._note_main` 调用）。

2026-11-27 起走 `guji land`（待审清理计划 1.7）：取 ★ main 包 → `guji land <册> --apply`（新待审格对着中心库条目对账，没变不动、
变了就地覆盖，rev 不升、不整张换单，只发有变的册）。不再调 cv 的 `republish.py issue`／`proof_cycle.py status`，也不再有「旧单已有票就不自动换」的闸：
票按条目记，对账不动条目 id，票不丢；只有挪格且章上还有按旧 rev 记的票时 land 自己拒绝（退出码 4，要先 `guji collect` 落票）。
是否已对到当前 main：看 `<工作区>/reports/<册>/_land/landed.json` 里记的包标签＝★ main 标签（取代以前比线上单 `rev-<rev>` 包）。

book-text 默认不动（land 只改条目与线上单）；要连机器改字一起落 book-text：`GUJI_AUTO_LAND_TEXT=1`（land `--book-text --text-apply`）。
重出要 5–10 分钟，所以起一个脱离终端的子进程跑，日志在 `<工作区>/reports/<册>/_publish/auto_issue.log`。

环境变量：`GUJI_DATA_TOKEN_PROD`（推库）、`GUJI_DATA_TOKEN_READ`（读包）、`GUJI_BOOK_TEXT`（book-text 仓，缺省 /home/user/book-text，只在 `GUJI_AUTO_LAND_TEXT=1` 时用）、
`GUJI_CV_REPO`（cv 仓，只用来补 PYTHONPATH）、`GUJI_AUTO_ONLINE_LISTS=0` 可整体关掉。
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import urllib.request

_BOOK_ID_RE = re.compile(r"[0-9a-z]{10}")
DATA = "https://data.openguji.com"


def _guji_cmd() -> list[str]:
    """`guji` 命令：GUJI_BIN → 本解释器同目录的 guji → PATH 上的 guji → `python -c` 直接调入口。
    标 main 钩子在别的会话的 venv 里起，PATH 上常没有 guji（QTW 11-07 踩过）。"""
    if os.environ.get("GUJI_BIN"):
        return [os.environ["GUJI_BIN"]]
    here = os.path.join(os.path.dirname(sys.executable), "guji")
    if os.path.exists(here):
        return [here]
    import shutil
    if shutil.which("guji"):
        return ["guji"]
    return [sys.executable, "-c", "import sys; from open_guji_cv.cli_v2 import main; sys.argv[0] = 'guji'; sys.exit(main())"]


GUJI = _guji_cmd()


def _cv_repo() -> str:
    """cv 仓：GUJI_CV_REPO → 本解释器装的 open_guji_cv 所在仓 → 老默认。
    写死老路径会用到过期 checkout（11-16：旧 cv 的 export_guji_format 要 --meta，007–015 自动重出全败）。"""
    if os.environ.get("GUJI_CV_REPO"):
        return os.environ["GUJI_CV_REPO"]
    try:
        import importlib.util
        spec = importlib.util.find_spec("open_guji_cv")
        if spec and spec.origin:
            root = os.path.dirname(os.path.dirname(spec.origin))
            if os.path.exists(os.path.join(root, "open_guji_cv", "__init__.py")):
                return root
    except Exception:  # noqa: BLE001
        pass
    return "/home/user/open-guji/open-guji-cv"


def _cfg() -> dict:
    return {"book_text": os.environ.get("GUJI_BOOK_TEXT", "/home/user/book-text"), "cv": _cv_repo()}


def ident(book: str, ws: str | None = None) -> tuple[str | None, str | None]:
    """册名 → (书 id, book-text 章号)。按册配置（cv `core/volume_id`，11-02 统一册号）；
    书 id 依次取册 yaml 的 `book_id`、工作区目录名 `<书id>-<书名>`；老 cv 没有 volume_of 时只认殿本 volNN。"""
    if ws:
        os.environ.setdefault("GUJI_WORKSPACE", ws)
    try:
        from ._cv import volume_of
        v = volume_of(book)
        bid = v.book_id
        if not bid and ws:
            from .review.pending_items import text_id_of_ws
            bid = text_id_of_ws(ws)
        if not (bid and _BOOK_ID_RE.fullmatch(bid)):
            bid = None                     # 不再把 volNN 缺省当殿本：认不出书 id 就报缺，别的书不误指殿本
        return bid, v.chapter
    except Exception:  # noqa: BLE001 —— 老 cv 没有 volume_of：认不出，报缺（不再按殿本 volNN 猜）
        return (None, None)


def board_ident(book: str, ws: str | None = None) -> tuple[str | None, str | None]:
    """看板（中心库 progress.volume）用的 (书 id, 册号)：册号按全书册号位数（`VolumeId.label`，如史記 01–42），
    不用 book-text 章号——12-20 巡检：章号曾是三位（001），看板同册两行并存。"""
    bid, ch = ident(book, ws)
    if not (bid and ch):
        return bid, ch
    try:
        from ._cv import volume_of
        lab = volume_of(book).label
        return bid, (lab or ch)
    except Exception:  # noqa: BLE001
        return bid, ch


def book_text_dir(book_text: str, book_id: str) -> str:
    """book-text 条目目录：Book/<id 倒数第三>/<倒数第二>/<末字>/<id>。"""
    return f"{book_text}/Book/{book_id[-3]}/{book_id[-2]}/{book_id[-1]}/{book_id}"


def _main_cv_version(book: str, label: str, ws: str | None) -> str | None:
    """这个包 manifest 里的 cv 正式版（三段数字）；读不到、非正式版（dev 版）→ None。"""
    try:
        from .datastore import packs
        v = str((packs.pack_manifest(book, label, ws=ws) or {}).get("cv_version") or "")
        return v if v and v.replace(".", "").isdigit() else None
    except BaseException:  # noqa: BLE001 —— 附加信息，取不到不挡标 main
        return None


def record_main(book: str, label: str, ws: str | None = None) -> None:
    """把「这册现在的 ★ main 标签」记到后台看板（progress.volume.extra 的 a31.main），页面据此标出线上单有没有追上 main。
    只写看板、永远不抛；连不上库（没有 GUJI_DATA_TOKEN／没装 cv）就静默跳过。"""
    try:
        bid, ch = board_ident(book, ws)
        if not (bid and ch):
            return
        if not (os.environ.get("GUJI_DATA_TOKEN") or os.environ.get("GUJI_DATA_SQLITE")):
            return
        from ._cv import connect
        body: dict = {"extra": {"a31.main": {"label": label, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}}
        cvv = _main_cv_version(book, label, ws)           # 契约第 7 项：标 main 时顺手写 progress_volume.cv_version（取不到就不写，不推算）
        if cvv:
            body["cv_version"] = cvv
        payload = json.dumps(body)
        with connect() as con:
            con.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)", (bid, ch, payload, "A31"))
    except Exception as e:  # noqa: BLE001
        print(f"（后台看板没记上 main 标签 {book}/{label}：{type(e).__name__}: {e}）", file=sys.stderr)


def record_land(book: str, label: str, *, kind: str, ws: str | None = None, source: str | None = None, commit: str | None = None) -> None:
    """把「书文据以落的包」记到后台看板（progress.volume.extra 的 ``bt.land``：label、at、kind、source、commit）。
    ``kind``：swap（整包换）／patch（按格补丁，label 是补丁所依的包）。scada ILK-13 拿它与 ``a31.main`` 比，判书文是否跟上 ★main（CV0 12-29）。
    中心库不公开，可写包标签（book-text 公开仓仍只写切分指纹）。只写看板、永远不抛；连不上库就静默跳过。"""
    try:
        if not label:
            return
        bid, ch = board_ident(book, ws)
        if not (bid and ch):
            return
        if not (os.environ.get("GUJI_DATA_TOKEN") or os.environ.get("GUJI_DATA_SQLITE")):
            return
        from ._cv import connect
        rec = {"label": label, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kind": kind}
        if source:
            rec["source"] = source
        if commit:
            rec["commit"] = commit[:12]
        with connect() as con:
            con.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)", (bid, ch, json.dumps({"extra": {"bt.land": rec}}), "A31"))
    except Exception as e:  # noqa: BLE001
        print(f"（后台看板没记上落盘来源包 {book}/{label}：{type(e).__name__}: {e}）", file=sys.stderr)


def _note_round(bid: str, label: str) -> None:
    try:
        from .iterate.progress_rounds import note_main_round
        note_main_round(bid, label)
    except Exception as e:  # noqa: BLE001
        print(f"（看板没占上这一轮：{e}）")


def _promote_from_packs(bid: str, ch: str, label: str) -> bool:
    """标 main 后：这册 ★main 包存包时已把人审率写进 extra['cv.packs']（`pack_stats.record`）→ 直接转成看板的包口径 `cv.pack`
    并收这一轮（`auto_round`）。库里没有这个包的数（旧包、存包的机器没连库）返回 False，由调用方走老办法（下包重算）。"""
    try:
        import json
        import time
        from ._cv import connect
        from .iterate.progress_rounds import auto_round
        from .pack_stats import pack_of
        with connect() as conn:
            row = conn.execute("SELECT extra, cells_total, human_judged, stage, frozen_version FROM progress.volume "
                               "WHERE book_id = %s AND vol = %s", (bid, ch)).fetchone()
            st = pack_of((row[0] if row else None), label)
            if not st:
                return False
            from .pack_stats import board_fields
            cur = dict(zip(("cells_total", "human_judged", "stage", "frozen_version"), row[1:])) if row else {}
            pack = {"label": label, "cells": st["cells"], "review": st["review"], "rate": round(st["review"] / st["cells"], 5),
                    "pick": "main", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            conn.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)",
                         (bid, ch, json.dumps({"extra": {"cv.pack": pack}, **board_fields(row[0], label, cur)}, ensure_ascii=False), "A31"))
        auto_round(bid, label)
        print(f"包口径人审率取自存包时的统计：{label} 待审 {st['review']} / {st['cells']} 格，已写看板并收轮")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"（从存包统计取人审率没成 {bid}/{ch}/{label}：{type(e).__name__}: {e}；改走下包重算）", file=sys.stderr)
        return False


def push_pack_rate(book: str, ws: str | None, label: str | None = None) -> None:
    """标 main 后在后台统计这册 ★main 包的人审率，写进后台看板（progress.volume.extra['cv.pack']）。
    要 ai-team 检出（GUJI_AITEAM_REPO，缺省 ~/ai-team）、工作区、GUJI_DATA_TOKEN；缺了就静默跳过。永远不抛。"""
    try:
        bid, ch = ident(book, ws)
        if not ws or not (bid and ch):
            return
        if not (os.environ.get("GUJI_DATA_TOKEN") or os.environ.get("GUJI_DATA_SQLITE")):
            return
        if label:
            _note_round(bid, label)   # 先占位：后面的统计跑不成，看板也看得到这一轮
            if _promote_from_packs(bid, board_ident(book, ws)[1] or ch, label):
                return                # 存包时已随包算好待审数：直接用，不用再下包重算（也不再依赖 ai-team 检出）
        from .progress_sync import RUN_PY, ensure_ai_team
        team = ensure_ai_team()     # 没有检出就自己浅克隆一份；以前这里缺检出静默跳过，看板包口径就此停住（11-08）
        run_py = str(team.joinpath(*RUN_PY)) if team else ""
        if not run_py:
            print("（包口径人审率没自动更新：没有 ai-team 检出且克隆失败；设 GUJI_AITEAM_REPO。看板「迭代轮次」已先占位，"
                  "之后 `guji-manager progress-sync --fix` 会补）")
            return
        out = os.path.join(ws, "reports", book, "_pack_rate")
        os.makedirs(out, exist_ok=True)
        # run.py 要调 `guji` 命令：venv 的 bin 可能不在 PATH 里，把 sys.executable 所在目录补到最前面
        env = dict(os.environ)
        env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
        with open(os.path.join(out, "run.log"), "ab") as f:
            # 包口径写完后接着汇总这一轮，写后台「迭代轮次」（每标一册更新一次，册数随之增长）
            cmd = [sys.executable, "-u", run_py, "--ws", ws, "--vol-names", book, "--pick", "main", "--out", out, "--push-progress", bid]
            nxt = [sys.executable, "-u", "-m", "guji_manager.iterate", "auto-round", "--book", bid, "--label", label] if label else None
            sh = " ".join(shlex.quote(x) for x in cmd) + (" && " + " ".join(shlex.quote(x) for x in nxt) if nxt else "")
            subprocess.Popen(["/bin/sh", "-c", sh], stdout=f, stderr=subprocess.STDOUT, start_new_session=True, env=env)
        print(f"包口径人审率已在后台统计并写看板{'，随后汇总本轮写「迭代轮次」' if label else ''}，日志 {out}/run.log")
    except Exception as e:  # noqa: BLE001
        print(f"（包口径人审率没起来：{e}）")


def promote_hints(book: str, label: str, ws: str | None) -> list[str]:
    """标 main 后的提示（GM2 12-06，只提示不动手，永远不抛）：
    ① 这册 land 过、上次对到的包 ≠ 新 main → 还没重新 land（殿本 43 册教训：重切升 main 后须 uid advance→db sync→land）；
    ② 新旧收尾目录并存（老册没 migrate-name 就局部重跑）→ 提示 `decide migrate-name`（史記 15 册 12-05；导出已按页并认，#1868）。"""
    out: list[str] = []
    if not ws:
        return out
    try:
        done = landed_pack(book, ws)
        if done and done != label:
            out.append(f"⚠ {book} 上次 land 对到 {done}，现在 main 是 {label}，线上还没重新 land；"
                       f"按序：guji uid advance {book} → guji db sync → guji land {book} --apply（别漏 uid advance）")
    except Exception:  # noqa: BLE001
        pass
    try:
        from .products_io import mixed_dirs
        from .snap.importer import products_root_for
        mx = mixed_dirs(products_root_for(Path(ws)), book)
        if mx:
            out.append(f"⚠ {book} 收尾产物新旧目录并存（char_decide {mx[0]} 页，seed_admit 另有 {mx[1]} 页）：读写已按页并认，"
                       f"但迁移没做完；要整理跑 cv 的 decide migrate-name {book}（见并存会拒迁，先看 doc 里并存的处理）")
    except Exception:  # noqa: BLE001
        pass
    return out


def auto_land_held(ws: str | None) -> str | None:
    """工作区在「标 main 不自动 land」暂缓表里就返回原因（书性质表＋规则表（行为 land.auto_hold））。"""
    import json
    from pathlib import Path
    wid = ""
    if ws:
        try:
            import importlib   # 晚绑定，免得拉进 import 环
            wid = importlib.import_module("guji_manager.datastore.pull").workspace_id(Path(ws))
        except (Exception, SystemExit):  # noqa: BLE001
            wid = Path(ws).name
    hold: dict = {}
    try:
        from . import book_policy
        books, rules = book_policy.load()
        for bid, bk in books.items():
            r = book_policy._eval(bk, rules)[0].get("land.auto_hold")
            if r:
                hold[bid] = r
        from . import account_registry
        for bid, r in account_registry.holds("auto_land_hold").items():     # 换包暂停（12-27 起由账校准登记表给出，不再走性质表 swap.state）
            hold[bid] = r
    except (OSError, ValueError) as e:
        # 暂缓表读不到（安装包缺 config/book_traits.json／book_rules.json 就会这样，SGW 12-25）不能当「没有暂缓」放过：一律不自动 land
        return f"config/book_traits.json／book_rules.json 读不到（{type(e).__name__}）：暂缓表读不到就不自动 land（装包缺文件？）"
    if os.environ.get("GUJI_AUTO_LAND_HOLD") is not None:
        raise SystemExit("GUJI_AUTO_LAND_HOLD 已取消：暂缓只由性质表／账校准登记表决定（要放行请改登记表）")
    if wid in hold:
        return hold[wid]
    # 按发布状态判：书文仓里没有这本书的目录＝没发布过（全上古文 GUJI-862 就是不推 book-text），缺省不自动 land；
    # 本机没有书文仓就判不了，不拦（拿不准不挡已出版的书）
    bt = os.environ.get("GUJI_BOOK_TEXT", "/home/user/book-text")
    if wid and len(wid) >= 3 and os.path.isdir(os.path.join(bt, "Book")):
        if not os.path.isdir(os.path.join(bt, "Book", wid[-3], wid[-2], wid[-1], wid)):
            return "书文仓里还没有这本书（没发布过）"
    return None


def chapter_in_book_text(bt: str | None, bid: str, ch: str) -> bool | None:
    """本机有 book-text 检出时，核这一章是否已入库（default/<章>.char.json 存在）。
    True＝已入库；False＝本机检出存在但没有这一章（尚在 2d/3a-3c、未到 3d 出 v0.1）；None＝本机没有 book-text 检出，不据此拦。"""
    if not bt or not bid or len(bid) < 3 or not os.path.isdir(os.path.join(bt, "Book")):
        return None
    d = os.path.join(book_text_dir(bt, bid), "default")
    if not os.path.isdir(d):
        return False
    names = {str(ch)}
    if str(ch).isdigit():
        n = int(ch)
        names |= {str(n), f"{n:02d}", f"{n:03d}"}
    return any(os.path.isfile(os.path.join(d, f"{nm}.char.json")) for nm in names)


def on_promote(book: str, label: str, ws: str | None = None) -> None:
    """cv 标 main 后调用。永远不抛：自动对账失败不能挡标 main。"""
    record_main(book, label, ws)
    push_pack_rate(book, ws, label)
    for h in promote_hints(book, label, ws):
        print(h)
    try:
        if os.environ.get("GUJI_AUTO_ONLINE_LISTS", "1") == "0":
            return
        bid, ch = ident(book, ws)
        if not (bid and ch):      # 认不出的册（试验册等）静默跳过，同 record_main
            return
        try:
            from . import ai_hold_dir as _ahd
            _ahd.require()
        except Exception as e:  # noqa: BLE001 —— 名单读不到（安装包／旧 seed）＝不自动 land
            print(f"（{book}：{e}；这一轮不自动 land，装检出版 manager 后手跑）")
            return
        why = auto_land_held(ws)
        if why:
            print(f"（{book} 在标 main 不自动 land 的暂缓表里：{why}；要 land 请手跑）")
            return
        c = _cfg()
        # 2026-12-30（2e 取消移至 3d）：book-text 里还没有这一章（尚在 2d 或 3a 重放），标 main 只入 uid 账，不自动 land 开待审卡
        if os.environ.get("GUJI_AUTO_LAND_FIRST") != "1" and chapter_in_book_text(c["book_text"], bid, ch) is False:
            print(f"（{book} 还没进 book-text（未到 3d 出 v0.1），标 main 不自动 land；等 3a–3c 完成后走 `guji text launch prepare {book}`）")
            return
        # 首发册（从没 land 过：无 landed.json）不自动上站：首发要等站点侧就绪（D1、页面登记），由 `guji text launch` 或人显式 land；
        # 要恢复旧行为设 GUJI_AUTO_LAND_FIRST=1（MJ 脉经 11-28：标 main 自动起 land 被杀）
        # 「没上过站」不能只看本机 landed.json（只记在上次 land 的那台机器上）：数据目录里已有这册待审条目文件＝上过站
        # （ZM 12-03 殿本 43 册：p1 单页重切标 main 后没重新 land，网站 14 条仍是旧框旧图）
        if ws and landed_pack(book, ws) is None and not items_on_site(bid, ch, ws) \
                and os.environ.get("GUJI_AUTO_LAND_FIRST") != "1":
            print(f"（{book} 还没上过站，标 main 不自动 land；首发走 `guji text launch prepare {book}`，或设 GUJI_AUTO_LAND_FIRST=1 开自动）")
            return
        missing = [n for n, ok in (("GUJI_DATA_TOKEN_PROD", bool(os.environ.get("GUJI_DATA_TOKEN_PROD"))),
                                   ("GUJI_DATA_TOKEN_READ", bool(os.environ.get("GUJI_DATA_TOKEN_READ"))),
                                   ("工作区", bool(ws)),
                                   ("book-text", os.environ.get("GUJI_AUTO_LAND_TEXT") != "1" or os.path.isdir(c["book_text"]))) if not ok]
        if missing:
            print(f"⚠ 线上待审条目没自动对到新 main（缺 {'、'.join(missing)}），网站还是旧框旧图。"
                  f"{relanding_hint(book, bid, ws)}；或换到有这些的机器上跑 `python -m guji_manager.online_lists --vol {book} -w <工作区>`")
            return
        log_dir = os.path.join(ws, "reports", book, "_publish")
        os.makedirs(log_dir, exist_ok=True)
        log = os.path.join(log_dir, "auto_issue.log")
        with open(log, "ab") as f:
            subprocess.Popen([sys.executable, "-u", "-m", "guji_manager.online_lists", "--vol", book, "-w", ws, "--label", label],
                             stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        print(f"线上单自动对账（guji land）已在后台起（5–10 分钟），日志 {log}")
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 线上待审条目自动对账没起来（{e}）。{relanding_hint(book, None, ws)}")


def relanding_hint(book: str, bid: str | None, ws: str | None) -> str:
    """标 main 后没能自动 land 时的手跑次序（ZM 12-03：单页重切升 main 后须 uid 入账→推库→land）。"""
    w = ws or "<工作区>"
    return (f"手跑：guji uid sync {book} -w {w}（入账并推库）→ guji land {book} -w {w} --text-id {bid or '<书id>'} --apply；"
            f"核对：python -m guji_manager.online_lists --audit {book} -w {w}")


def items_on_site(bid: str, ch: str, ws: str) -> bool:
    """数据目录里这册的待审条目文件在且非空（随 db pull 从中心库来，不分机器）＝这册上过站。取不到数据目录当 False。"""
    try:
        from pathlib import Path

        from .datastore.workcopy import data_dir
        from .review.pending_items import items_path
        p = items_path(data_dir(Path(ws)), bid, ch)
        return p.exists() and p.stat().st_size > 0
    except (Exception, SystemExit):  # noqa: BLE001  data_dir 认不出工作区时 SystemExit
        return False


def _pypath(cv: str) -> str:
    """子进程 PYTHONPATH：cv ＋ 本 manager ＋ 原来的。不能只写 cv：整个盖掉原值会把 guji-manager 挤出路径，
    cv 里已搬走的命令（products pack list 等）就只打一句「已搬到 guji-manager」（11-16 --audit 12 册全报没有 ★ main 包）。"""
    mgr = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.pathsep.join(x for x in (cv, mgr, os.environ.get("PYTHONPATH", "")) if x)


def _packs(vol: str, ws: str, env: dict) -> list[dict]:
    r = subprocess.run([*GUJI, "products", "pack", "list", vol, "-w", ws], capture_output=True, text=True, env=env)
    out = r.stdout
    if "已搬到" in out or (r.returncode and not out.strip()):
        raise RuntimeError(f"`guji products pack list {vol}` 没出包清单（{(out or r.stderr).strip()[:120]}）：多半 guji-manager 不在子进程的 PYTHONPATH 上")
    rows = []
    for ln in out.splitlines():
        parts = ln.lstrip("★ ").split("\t")
        if len(parts) >= 2 and parts[0].strip().startswith("products/"):
            m = re.search(r"cv (\S+) 语料 (\d+)", ln)
            rows.append({"star": ln.startswith("★"), "label": parts[0].strip().rsplit("/", 1)[1], "size": int(parts[1]),
                         "cv": m.group(1) if m else None, "corpus": m.group(2) if m else None})
    return rows


def landed_pack(vol: str, ws: str) -> str | None:
    """这册上次 `guji land --apply` 对到的包标签（`_land/landed.json` 的 pack）；没落过返回 None。"""
    from .util.jsonio import read_json
    # 路径同 `land.landed_path`（不 import land：那条边把 online_lists 拉进 collect／land 的大 import 环）
    return (read_json(Path(ws) / "reports" / vol / "_land" / "landed.json", {}) or {}).get("pack")


def _text_follow(vol: str, ws: str, bid: str, label: str, c: dict, read_env: dict, write_env: dict, *, fetch: bool, rc: int) -> int:
    """根治 12-20 史記 30 册：条目对账（land）不碰 book-text 的 cord，标 main 后 book-text 一直停在旧包的框、没人发现。
    这里补上：book-text 与 ★main 包不是同一切分就**只干跑报告**（12-27 起不自动真换；真换用 `guji swap main-audit --fix-text`）：
    写 reports/<册>/_land/text_gap.json 并打 ⚠，返回 5。永远不抛。"""
    if not os.path.isdir(c["book_text"]):
        return rc
    try:
        from .snap.importer import products_root_for
        from .swap.main_audit import sync_text
        if fetch:
            pj = products_root_for(Path(ws)) / vol / ".pack.json"
            have = None
            try:
                have = json.loads(pj.read_text(encoding="utf-8")).get("label")
            except (OSError, ValueError):
                pass
            if have != label:
                subprocess.run([*GUJI, "products", "pack", "fetch", vol, "--label", label, "-w", ws, "--force"], env=read_env, capture_output=True)
        res = sync_text(vol, ws, bid, Path(c["book_text"]), label, write_env, guji=GUJI, ident=ident, apply=False)
    except Exception as e:  # noqa: BLE001
        res = {"status": "blocked", "why": f"对账换包异常：{e}"}
    print(f"{vol}: book-text 对账 {res['status']} {res['why']}".rstrip())
    gp = Path(ws) / "reports" / vol / "_land" / "text_gap.json"
    if res["status"] in ("ok", "synced"):
        try:
            gp.unlink()
        except OSError:
            pass
        return rc
    print(f"⚠ {vol}: book-text 没跟上 main 包 {label}（{res['status']}）：{res['why']}；手动 `guji swap main-audit --fix-text` 或按 guji-agent 经验页处理")
    try:
        gp.parent.mkdir(parents=True, exist_ok=True)
        gp.write_text(json.dumps({"label": label, **res}, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return rc or 5


def follow_main(vol: str, ws: str) -> int:
    """前台跑完整流程；返回 0＝已对账或无需对账，非 0＝该人工处理（原因已打印）。
    ★ main 包已对过 → 跳过；否则补原图、取 main 包、`guji land --apply`（对账＋推库＋发站，没变的册不发）。"""
    c = _cfg()
    base = {**os.environ, "PYTHONPATH": _pypath(c["cv"]), "GUJI_WORKSPACE": ws}
    read_env = {**base, "GUJI_DATA_TOKEN": os.environ["GUJI_DATA_TOKEN_READ"]}
    write_env = {**base, "GUJI_DATA_TOKEN": os.environ["GUJI_DATA_TOKEN_PROD"]}
    bid, ch = ident(vol, ws)
    if not (bid and ch):
        print(f"{vol}: 认不出书 id 或章号（册 yaml 写上 book_id、volume）"); return 1
    try:
        rows = _packs(vol, ws, read_env)
    except RuntimeError as e:
        print(f"{vol}: {e}"); return 1
    star = next((r for r in rows if r["star"]), None)
    if not star:
        print(f"{vol}: 没有 ★ main 包"); return 1
    done = landed_pack(vol, ws)
    if done == star["label"]:
        print(f"{vol}: 条目已对到 main 包 {star['label']}")
        return _text_follow(vol, ws, bid, star["label"], c, read_env, write_env, fetch=True, rc=0)
    print(f"{vol}: 条目上次对到 {done or '（没对过）'}，main 是 {star['label']}，走 guji land 对账")
    # 先按新 main 入账（幂等；同进程的标 main 入账钩子可能还没跑完）：land 给条目盖 u、格号闸都按账（ZM 12-03 次序：入账→推库→land）
    try:
        import importlib   # 晚绑定：直接 import uid.promote 会把本模块拉进 uid 的老环
        uid_sync = importlib.import_module("guji_manager.uid.promote").sync
        r = uid_sync(vol, star["label"], ws, src="promote")
        if r.get("status") in ("pull_failed", "push_failed"):
            print(f"{vol}: ⚠ 身份账入账／推库没成（{r['status']}：{r.get('msg', '')}），land 可能被格号闸拦")
    except (Exception, SystemExit) as e:  # noqa: BLE001
        print(f"{vol}: ⚠ 身份账入账没成（{e}），照旧 land")
    subprocess.run([*GUJI, "source", "pull", vol, "-w", ws], env=read_env, capture_output=True)
    rc = subprocess.run([*GUJI, "products", "pack", "fetch", vol, "--label", star["label"], "-w", ws, "--force"], env=read_env).returncode
    if rc:
        print(f"{vol}: 取 main 包 {star['label']} 失败（退出码 {rc}）"); return rc
    cmd = [*GUJI, "land", vol, "-w", ws, "--text-id", bid, "--apply"]
    if os.environ.get("GUJI_AUTO_LAND_TEXT") == "1":
        cmd += ["--book-text", c["book_text"], "--text-apply"]
    for _ in range(3):   # 读库偶发 500／握手失败；3＝发站没成、4＝land 拒绝（挪格＋旧票），重跑也一样，不重试
        rc = subprocess.run(cmd, env=write_env).returncode
        if rc in (0, 3, 4):
            break
        time.sleep(60)
    if rc in (0, 3):
        rc = _text_follow(vol, ws, bid, star["label"], c, read_env, write_env, fetch=False, rc=rc)
    print(f"{vol}: land 退出码 {rc}" + {3: "（发站没成或线上格数对不上，见上面日志；修好后手动触发 proofing-sync only=…）",
                                      4: "（land 拒绝：挪格且章上还有按旧 rev 记的票，先 guji collect 落票）",
                                      5: "（land 成了，但 book-text 没跟上 main 包，见上面 ⚠）"}.get(rc, ""))
    return rc


def _vol_list(spec: str) -> list[str]:
    """`005-015,020` → ['005',…,'015','020']（3 位册号）。"""
    out: list[str] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part and part.replace("-", "").isdigit():
            a, b = part.split("-", 1)
            out += [str(i).zfill(len(a)) for i in range(int(a), int(b) + 1)]
        else:
            out.append(part)
    return out


def _live_list(bid: str, ch: str) -> dict:
    with urllib.request.urlopen(f"{DATA}/proof/{bid}/{ch}.pending.json") as r:
        return json.loads(r.read())


def audit(vols: list[str], ws: str, fix: bool = False) -> int:
    """核对网站上各册待审单：①条目上次对到的包 = 当前 ★ main 包（land 的 landed.json）？②每格 alt（相似字备选）非空？
    不一致打印并返回非 0；`fix` 时对「落后于 main」的册调 follow_main（guji land 对账）。
    11-16 起因：x1 标 main 后自动重出大半失败，网站上 005–015 还是 11-08 的旧单，格子没有备选字，没人发现。
    建议标 main 后（on_promote 已调 follow_main）和每日各跑一次。"""
    c = _cfg()
    read_env = {**os.environ, "PYTHONPATH": _pypath(c["cv"]), "GUJI_DATA_TOKEN": os.environ.get("GUJI_DATA_TOKEN_READ", os.environ.get("GUJI_DATA_TOKEN", ""))}
    bad = 0
    for vol in vols:
        bid, ch = ident(vol, ws)
        if not (bid and ch):
            print(f"{vol}: 认不出书 id 或章号"); bad += 1; continue
        try:
            rows = _packs(vol, ws, read_env)
        except RuntimeError as e:
            print(f"{vol}: ✗ {e}"); bad += 1; continue
        star = next((r for r in rows if r["star"]), None)
        if not star:
            print(f"{vol}: 没有 ★ main 包，跳过"); continue
        try:
            doc = _live_list(bid, ch)
        except Exception as e:  # noqa: BLE001
            print(f"{vol}: 线上没有单子（{e}）"); bad += 1; continue
        rev = doc.get("rev")
        cells = doc.get("cells") or []
        # 12-23（QTW）：候选看 cands.list（新字段），旧 alt 只在没有 cands 时才算；cands 有候选而 top 缺／0 另报
        no_alt = sum(1 for x in cells if not x.get("alt") and not (x.get("cands") or {}).get("list"))
        top0 = sum(1 for x in cells if (x.get("cands") or {}).get("list") and not int((x.get("cands") or {}).get("top") or 0))
        # 条目化后线上单 rev 不再随 main 升（land 就地改），不能比 rev 包；看这册上次 land 对到的包＝★ main 包。
        done = landed_pack(vol, ws)
        stale = done != star["label"]
        msgs = []
        if stale:
            msgs.append(f"落后于 main {star['label']}（条目上次对到 {done or '（没对过）'}，线上 {rev}）")
        if no_alt:
            msgs.append(f"{no_alt}/{len(cells)} 格没有候选字（cands／alt 都空）")
        if top0:
            msgs.append(f"{top0}/{len(cells)} 格 cands 有候选而 top=0（卡面只剩「还有 N 个」；guji pending cands-top）")
        if not msgs:
            print(f"{vol}: ok（{rev}，{len(cells)} 格，候选齐）"); continue
        bad += 1
        print(f"{vol}: ✗ " + "；".join(msgs))
        if fix and stale:
            if follow_main(vol, ws) == 0:
                bad -= 1
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="把一册线上待审条目对到 ★ main 包（guji land；标 main 后自动调，也可手动跑）；--audit 核对各册")
    ap.add_argument("--vol", help="单册：重出")
    ap.add_argument("--audit", help="核对这些册（如 005-015,020）：单子出自的包是否 ★ main、每格 alt 是否非空；有问题退出码 1")
    ap.add_argument("--fix", action="store_true", help="--audit 时顺带重出落后的册")
    ap.add_argument("-w", "--ws", required=True)
    ap.add_argument("--label", default="", help="（只做记录）刚标 main 的标签")
    a = ap.parse_args(argv)
    if a.audit:
        return audit(_vol_list(a.audit), a.ws, fix=a.fix)
    if not a.vol:
        ap.error("要 --vol 或 --audit")
    return follow_main(a.vol, a.ws)


if __name__ == "__main__":
    sys.exit(main())
