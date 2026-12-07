"""`guji family`：形近字族「找数据→聚类出页→训练→登记」流水的薄包装（GM4 定接口，GM2 实现，12-06）。

    guji family cluster   <书> <字族名>    gold→scan→crops→cluster，写 family_state.json（作废旧页）
    guji family name-page <书> <字族名>    调 review-pages build pair_whitelist 出名页，记 page_cluster_id
    guji family train     <书> <字族名>    gold→crops→outsiders→train→clf→report（页与聚类不一致 exit 3）
    guji family register  <书> <字族名>    退档检查（exit 1）后拷 pair_clf／model 进数据目录；不自动推库

只定位 `family_flow.py`、校验 spec、拼参数、查状态、调用它；逻辑都在 family_flow.py（guji-agent 仓
`plugins/guji/templates/shape-family/`），这里不重写。用法见 doc/2-自动化流程/形近字族命令.md。

退出码：0 成功（含「无需聚类」）；1 pair_clf 退档拒绝登记；2 缺文件／spec 不合格／前置步骤没跑；
3 聚类重做后名页还是旧的；4 缺可选依赖（`pip install guji-manager[family]`）。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

#: spec 必填项（GM4 接口第二·补节）：缺一项 exit 2
REQUIRED = ("name", "chars", "outsiders", "fold", "p_min", "sim_model", "norm_stroke")
FOLD = "volume_mod_5"


class Exit(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code = code
        self.msg = msg


# ───────────── spec ─────────────
def load_spec(path: Path) -> dict:
    if not path.is_file():
        raise Exit(2, f"✗ spec 不存在：{path}（缺省 <ws>/families/<字族名>.yaml，或 --spec）")
    import yaml
    spec = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(spec, dict):
        raise Exit(2, f"✗ spec 不是 YAML 映射：{path}")
    return spec


def check_spec(spec: dict, cv_sim: str | None) -> None:
    miss = [k for k in REQUIRED if spec.get(k) in (None, "", [], {})]
    if miss:
        raise Exit(2, "✗ spec 缺必填项：" + "、".join(miss)
                   + "\n  （outsiders 规则、fold: volume_mod_5、p_min、sim_model、norm_stroke；见 doc/2-自动化流程/形近字族命令.md）"
                   + ("\n  norm_stroke 不传笔画宽请写 0（null 或不写都算缺项）" if "norm_stroke" in miss else ""))
    bad = []
    if spec["fold"] != FOLD:
        bad.append(f"fold 只认 {FOLD}（册号%5），现为 {spec['fold']!r}")
    try:
        p = float(spec["p_min"])
        if not 0 < p < 1:
            raise ValueError
    except (TypeError, ValueError):
        bad.append(f"p_min 要写 0~1 的数，现为 {spec['p_min']!r}")
    if not isinstance(spec["outsiders"], (dict, list)):
        bad.append("outsiders 要写规则（映射）或带来源册号的格号清单")
    if bad:
        raise Exit(2, "✗ spec 不合格：\n  " + "\n  ".join(bad))
    sm = str(spec["sim_model"]).lower()
    if cv_sim and not (cv_sim.lower().startswith(sm) or sm.startswith(cv_sim.lower())):
        raise Exit(2, f"✗ spec.sim_model={sm} 与当前 cv 的 glyph_match.sim_model（{cv_sim[:12]}）不一致："
                      "分类器与匹配用的嵌入不同，登记后会失效")


def cv_sim_sha(ws: Path, book: str, cv_root: str | None) -> str | None:
    """当前 cv 书配置里 glyph_match.sim_model 的权重 sha。cv 不在／取不到＝警告后返回 None（不拦）；
    各册 sim_model 不一致或没配（donor_sim_sha 返回空）＝exit 2。"""
    if not cv_root:
        print("⚠ 找不到 cv 根（--cv／GUJI_CV_ROOT）：跳过 sim_model 与族划分的核对", file=sys.stderr)
        return None
    try:
        sys.path.insert(0, str(Path(cv_root) / "scripts"))
        import build_pair_clf  # type: ignore
        data = os.environ.get("GUJI_DATA_ROOT", "/root/.guji-data/main")
        root = f"{data}/{book}" if os.path.isdir(f"{data}/{book}") else f"{data}/main/{book}"
        sha = build_pair_clf.donor_sim_sha(root, str(ws))
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 取不到 cv 的 glyph_match.sim_model（{type(e).__name__}: {e}）：跳过与 spec.sim_model 的比对", file=sys.stderr)
        return None
    if not sha:
        raise Exit(2, f"✗ 书 {book} 各册的 glyph_match.sim_model 不一致、没配或权重文件不在：先把册配置对齐再做字族")
    return sha


def check_groups(cv_root: str | None, chars: list[str]) -> None:
    """spec.chars 两两对须在 cv 字组登记表 near_groups/v2.json 里，且不是文意组（handling.methods==[] 或 wenyi mixed）→ 否则 exit 2。
    新成员不在登记表要先走 cv config/near_groups/shape_pairs.json（CV3 12-06）。cv 不在＝跳过。"""
    if not cv_root:
        return
    d = Path(cv_root) / "config" / "near_groups"
    try:
        groups = json.loads((d / "v2.json").read_text(encoding="utf-8"))["groups"]
        wenyi = json.loads((d / "wenyi.json").read_text(encoding="utf-8")).get("groups", {})
    except (OSError, ValueError, KeyError):
        print("⚠ 读不到 cv 的 near_groups 登记表，跳过族划分校验", file=sys.stderr)
        return
    pairs = {k: g for g in groups.values() for k in g.get("pairs", {})}
    mixed = set()
    for w in wenyi.values():
        if w.get("wenyi_kind") == "mixed":
            cs = sorted(set(w["chars"]))
            mixed |= {a + b for i, a in enumerate(cs) for b in cs[i + 1:]}
    cs = sorted(set(chars), key=ord)
    missing, wen = [], []
    for i, a in enumerate(cs):
        for b in cs[i + 1:]:
            g = pairs.get(a + b)
            if g is None:
                missing.append(a + b)
            elif g.get("handling", {}).get("methods") == [] or a + b in mixed:
                wen.append(a + b)
    if wen:
        raise Exit(2, f"✗ 这些字对是文意组，不走本流程（按文意判）：{'、'.join(wen)}")
    if missing:
        raise Exit(2, f"✗ 这些字对不在 cv 字组登记表：{'、'.join(missing)}\n  先把新成员加进 cv config/near_groups/shape_pairs.json（cv #2694 隷组例）并重建登记表")


# ───────────── 路径与状态 ─────────────
def find_flow(ws: Path, explicit: str | None) -> Path:
    cands = []
    if explicit:
        cands.append(Path(explicit))
    if os.environ.get("GUJI_FAMILY_FLOW"):
        cands.append(Path(os.environ["GUJI_FAMILY_FLOW"]))
    cands += [ws / "families" / "family_flow.py", ws / "code" / "family_flow.py"]
    rel = Path("plugins/guji/templates/shape-family/family_flow.py")
    for root in (os.environ.get("GUJI_AGENT_ROOT"), str(Path.home() / "guji-agent"), "/home/user/guji-agent"):
        if root:
            cands.append(Path(root) / rel)
    for c in cands:
        if c.is_file():
            return c
    raise Exit(2, "✗ 找不到 family_flow.py。设环境 GUJI_AGENT_ROOT 指到 guji-agent 仓根（含 plugins/guji/templates/shape-family/family_flow.py），"
                  "或 --flow / GUJI_FAMILY_FLOW 直接给文件；已找过：" + "、".join(str(c) for c in cands))


def find_cv(explicit: str | None) -> str | None:
    if explicit:
        return explicit
    if os.environ.get("GUJI_CV_ROOT"):
        return os.environ["GUJI_CV_ROOT"]
    try:
        spec = importlib.util.find_spec("open_guji_cv")
        if spec and spec.origin:
            root = Path(spec.origin).resolve().parents[1]
            if (root / "scripts").is_dir():
                return str(root)
    except Exception:  # noqa: BLE001
        pass
    return None


class Ctx:
    def __init__(self, a):
        self.book, self.name = a.book, a.name
        self.ws = Path(a.ws or os.environ.get("GUJI_WORKSPACE") or ".").expanduser().resolve()
        self.spec_path = Path(a.spec) if a.spec else self.ws / "families" / f"{a.name}.yaml"
        self.work = Path(a.work) if a.work else self.ws / "experiments" / f"family-{a.name}"
        self.text = a.text or a.book
        self.text_defaulted = not a.text
        self.dry = a.dry_run
        self.flow_arg, self.cv_arg = a.flow, a.cv
        self.state_path = self.work / "family_state.json"

    def state(self) -> dict:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_state(self, **kv) -> None:
        st = self.state()
        st.update(kv)
        self.work.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")

    def data_root(self) -> str:
        data = os.environ.get("GUJI_DATA_ROOT", "/root/.guji-data/main")
        return f"{data}/{self.book}" if os.path.isdir(f"{data}/{self.book}") else f"{data}/main/{self.book}"


def flow_cmd(c: Ctx, flow: Path, cv: str | None, stage: str, extra: list[str] = ()) -> list[str]:
    cmd = [sys.executable, str(flow), stage, str(c.spec_path), "--ws", str(c.ws), "--wsid", c.book,
           "--work", str(c.work), "--text", c.text]
    if cv:
        cmd += ["--cv", cv]
    return cmd + list(extra)


def run_stages(c: Ctx, flow: Path, cv: str | None, stages: list[str], reads: str, writes: str, extra: dict | None = None) -> int:
    extra = extra or {}
    if c.dry:
        print(f"[dry-run] 读：{reads}\n[dry-run] 写：{writes}（不执行、不写文件、不碰库）")
    for st in stages:
        cmd = flow_cmd(c, flow, cv, st, extra.get(st, []))
        print(("[dry-run] " if c.dry else "▶ ") + " ".join(cmd))
        if not c.dry:
            rc = subprocess.run(cmd).returncode
            if rc:
                print(f"✗ family_flow {st} 退出码 {rc}", file=sys.stderr)
                return rc
    return 0


def _need_deps() -> None:
    miss = [m for m in ("sklearn", "torch") if importlib.util.find_spec(m) is None]
    if miss:
        raise Exit(4, f"✗ 缺依赖：{'、'.join(miss)}。pip install 'guji-manager[family]'")


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _page_ok(c: Ctx) -> None:
    st = c.state()
    if st.get("no_cluster"):
        return
    if not st.get("cluster_id") or st.get("page_cluster_id") != st.get("cluster_id"):
        raise Exit(3, "✗ 聚类已重做，名页还是旧的（或没出过页）：先 `guji family name-page`、发页、收到票后再继续")


def flow_register_check(c: Ctx, flow: Path, cv: str | None) -> int:
    """family_flow register --dry-run：本族键退档／缺失 → 1，sim_model 不一致 → 2（判据都在 family_flow 里，这里不重写）。"""
    return subprocess.run(flow_cmd(c, flow, cv, "register", ["--dry-run"]), capture_output=True, text=True).returncode


# ───────────── 子命令 ─────────────
def _check_cell_shrink(c: Ctx, rows: list[list[str]]) -> None:
    """候选格所在册的 products/<册>/cell_shrink 必须已取到（只取 seed_admit/glyph_match 会让 crops 空栈报错）。"""
    vols = sorted({r[0].split(":")[0] for r in rows if r and r[0]})
    miss = [v for v in vols if not list((c.ws / "products" / v / "cell_shrink").glob("p*.json"))]
    if miss:
        raise Exit(2, f"✗ 这些册没有 cell_shrink 产物：{'、'.join(miss)}。crops 要按字框裁原图，先 "
                      "`guji products pack fetch <册>`（含 cell_shrink，不要只取 seed_admit／glyph_match）")


def cmd_cluster(c: Ctx, spec: dict, flow: Path, cv: str | None) -> int:
    if not c.dry:
        _need_deps()
    reads = "spec；中心库人裁事件（level=human）；products/<册>/ 的 seed_admit、glyph_match"
    writes = "gold.json cands.tsv cells.npz emb.npz emb_cands.npz png/ items.json clusters_shown.json cl_map.json family_state.json"
    if c.dry:
        return run_stages(c, flow, cv, ["gold", "scan", "crops", "cluster"], reads, writes)
    rc = run_stages(c, flow, cv, ["gold", "scan"], reads, writes)
    if rc:
        return rc
    cands = c.work / "cands.tsv"
    rows = [l.split("\t") for l in cands.read_text(encoding="utf-8").splitlines()[1:]] if cands.is_file() else []
    rows = [r for r in rows if len(r) > 4 and r[4] == ""]
    if not rows:
        print("无需聚类：没有无金标的候选格")
        c.save_state(no_cluster=True, cluster_id=None, page_cluster_id=None)
        return 0
    _check_cell_shrink(c, rows[:])
    rc = run_stages(c, flow, cv, ["crops", "cluster"], reads, writes)
    if rc:
        return rc
    items = c.work / "items.json"
    if not items.is_file():
        print("✗ cluster 没产出 items.json", file=sys.stderr)
        return 2
    c.save_state(no_cluster=False, cluster_id=_sha12(items), cluster_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                 page_cluster_id=None)
    print(f"聚类完成，cluster_id={c.state()['cluster_id']}；旧页已作废，下一步 guji family name-page {c.book} {c.name}")
    return 0


def cmd_name_page(c: Ctx, spec: dict, flow: Path, cv: str | None, per_page: int, out: str | None) -> int:
    items = c.work / "items.json"
    st = c.state()
    if not items.is_file() or not st.get("cluster_id"):
        raise Exit(2, f"✗ 没有 items.json 或 family_state.json 缺 cluster_id：先 `guji family cluster {c.book} {c.name}`")
    page = Path(out) if out else c.work / "page.html"
    argv = ["build", "pair_whitelist", "--items", str(items), "--book", c.text, "--out", str(page), "--per-page", str(per_page)]
    print(("[dry-run] " if c.dry else "▶ ") + "guji review-pages " + " ".join(argv))
    if c.dry:
        print(f"[dry-run] 读：items.json family_state.json；写：{page}、family_state.json（page_cluster_id）")
        return 0
    from .review_pages.__main__ import main as rp_main
    rc = rp_main(argv)
    if isinstance(rc, int) and rc:
        return rc
    c.save_state(page_cluster_id=st["cluster_id"], page_built_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
    print(f"✓ {page}\n发页本身仍是人手/总览做：发布后要 declare_capabilities {{db:{{}},user:{{}}}}；收到票后再 guji family train")
    return 0


def cmd_train(c: Ctx, spec: dict, flow: Path, cv: str | None) -> int:
    _page_ok(c)
    _need_deps()
    rc = run_stages(c, flow, cv, ["gold", "crops", "outsiders", "train", "clf", "report"],
                    "spec；中心库人裁事件；cells.npz emb.npz；字形库 output/glyph.db；cv scripts/build_pair_clf.py",
                    "gold.json model.json heldout.tsv audit.tsv emb_out.npz pair_labels.json pair_clf.new.json report.md family_state.json")
    if rc or c.dry:
        return rc
    model = json.loads((c.work / "model.json").read_text(encoding="utf-8"))
    if float(model.get("p_min", 0)) < float(spec["p_min"]):
        print(f"✗ model.json 的 p_min={model.get('p_min')} 低于 spec.p_min={spec['p_min']}", file=sys.stderr)
        return 2
    gold = json.loads((c.work / "gold.json").read_text(encoding="utf-8"))
    reg = flow_register_check(c, flow, cv) == 1
    c.save_state(trained_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), gold_n=len(gold), clf_regress=bool(reg))
    h = model.get("held", {})
    print(f"留出 n={h.get('n')} 硬错 {h.get('err_hard')} 给字 {h.get('give')}（错 {h.get('give_err')}）p_min={model.get('p_min')}"
          + ("\n⚠ pair_clf 本族有退档／缺失的对（register 会拒绝，详情跑 register --dry-run）" if reg else ""))
    return 0


def cmd_register(c: Ctx, spec: dict, flow: Path, cv: str | None, with_family: bool) -> int:
    _page_ok(c)
    new = c.work / "pair_clf.new.json"
    if not new.is_file():
        raise Exit(2, f"✗ 没有 {new}：先 `guji family train {c.book} {c.name}`")
    extra = (["--with-family"] if with_family else []) + (["--dry-run"] if c.dry else [])
    cmd = flow_cmd(c, flow, cv, "register", extra)
    print(("[dry-run] " if c.dry else "▶ ") + " ".join(cmd))
    rc = subprocess.run(cmd).returncode        # 退档 1、sim_model 不一致 2，由 family_flow 判（本族键并入现行 pair_clf，不整文件覆盖）
    if rc == 1:
        print("✗ 拒绝登记：本族有对比现行 pair_clf 退档或缺失（不提供 --force，补齐旧刻例重训）", file=sys.stderr)
    if rc or c.dry:
        return rc
    print("包装不自动推库：下一步 guji db pull → guji db push --dry-run → 推 → 读回（推库前必做）")
    return 0


# ───────────── 入口 ─────────────
def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="guji family", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, h in (("cluster", "聚类出名页材料"), ("name-page", "出名页"), ("train", "训练"), ("register", "登记（退档拒绝）")):
        p = sub.add_parser(name, help=h)
        p.add_argument("book", help="书 id（family_flow 的 --wsid，如全唐文 995ejelvk0）")
        p.add_argument("name", help="字族名（spec 的 name）")
        p.add_argument("--spec", default=None, help="缺省 <ws>/families/<字族名>.yaml")
        p.add_argument("--ws", "-w", default=None, help="书仓工作区，缺省 GUJI_WORKSPACE 或当前目录")
        p.add_argument("--text", default=None, help="文本 id，缺省同 <书>")
        p.add_argument("--work", default=None, help="缺省 <ws>/experiments/family-<字族名>")
        p.add_argument("--dry-run", action="store_true", help="只打印命令与读写文件，不执行")
        p.add_argument("--flow", default=None, help="family_flow.py 路径（缺省 GUJI_FAMILY_FLOW／GUJI_AGENT_ROOT 等）")
        p.add_argument("--cv", default=None, help="cv 根目录（缺省 GUJI_CV_ROOT 或 open_guji_cv 所在仓）")
        if name == "name-page":
            p.add_argument("--per-page", type=int, default=3)
            p.add_argument("--out", default=None)
        if name == "register":
            p.add_argument("--with-family", action="store_true", help="同时登记 K 类模型 model.json")
    return ap


def main(argv: list[str] | None = None) -> int:
    a = _parser().parse_args(argv)
    c = Ctx(a)
    try:
        spec = load_spec(c.spec_path)
        cv = find_cv(c.cv_arg)
        check_spec(spec, cv_sim_sha(c.ws, c.book, cv))
        check_groups(cv, list(spec["chars"]))
        if spec["name"] != c.name:
            raise Exit(2, f"✗ spec.name={spec['name']!r} 与命令行字族名 {c.name!r} 不一致")
        flow = find_flow(c.ws, c.flow_arg)
        if c.text_defaulted:
            print(f"提示：没给 --text，取同 <书>：{c.text}", file=sys.stderr)
        if a.cmd == "cluster":
            return cmd_cluster(c, spec, flow, cv)
        if a.cmd == "name-page":
            return cmd_name_page(c, spec, flow, cv, a.per_page, a.out)
        if a.cmd == "train":
            return cmd_train(c, spec, flow, cv)
        return cmd_register(c, spec, flow, cv, a.with_family)
    except Exit as e:
        print(e.msg, file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
