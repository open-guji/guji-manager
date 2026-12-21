# -*- coding: utf-8 -*-
"""Step 指纹覆盖守卫：Step 模块 import 的本仓模块要么在 `code_deps` 里，要么在下面登记了为什么不进。

`core/engine.py::code_hash` 只哈希 Step 自己的模块与 `spec.code_deps` 里**手列**的模块，不顺着 import 走。
Step 模块 import 了一个算法模块却没列进 `code_deps`，那个模块改了算法，各册产物照报「新鲜」、不重算——
指纹漏判，比多判过期更难发现（10-23 A20 普查时存量 11 个 Step 共 39 处）。

本测试只看 Step 模块自己的 import（含函数里的惰性 import），不看 `code_deps` 模块再往下 import 的东西。
新加的 import 必须二选一：
- 影响产物 → 列进 `code_deps`（本步 `code_hash` 随之变，各册这一步判过期，按 L 级写进 PR）；
- 不影响产物（只读路径、算库指纹、读图）→ 登进 `NOT_IN_FP`，写一句理由。

`EXISTING_GAPS` 是存量：多半影响产物，但现在补进 `code_deps` 会让那一步各册整体过期。
约定**搭车补**：哪一步下次本来就要改算法（`code_hash` 本来就要变）时，顺手把它的存量补进 `code_deps`
并从这里删掉，不额外多一次全量重跑。表只许减不许加。
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
from pathlib import Path

import open_guji_cv.steps  # noqa: F401  —— 注册全部 Step
from open_guji_cv.core.step import STEPS
from cv_paths import KEBEN, keben  # noqa: E402,F401  刻本缺省实现（新旧 cv 两种包名）

#: 框架层，进指纹的是 Step 本身对它们的用法，不单列。`open_guji_cv.cv_root` 只给仓根路径（cv #2263，GUJI_CV_ROOT），
#: 读到的 config／models 文件内容另有参数或 sha 进指纹，不按模块列（列进 NOT_IN_FP 会在 cv 未合前因「已不 import」红）
_FRAMEWORK = ("open_guji_cv.core", "open_guji_cv.products", "guji_manager.formats", "open_guji_cv.errors",
              "open_guji_cv.cv_root")

#: 不影响产物、不进指纹的 import：(Step 模块, 被 import 模块) → 理由
NOT_IN_FP: dict[tuple[str, str], str] = {
    ("open_guji_cv.gates.row_segment_gate", "open_guji_cv.impl.keben.row_boundaries"):
        "只取 row_split_extra 读 cells 列旗 jiazhu_row_split+N（cv 45d548e5，GUJI-774 书级钩子 jiazhu_step.row_split，缺省 None 不出旗）；"
        "旗由 row_segment 写进 cells，row_boundaries 已在 row_segment 指纹里，逻辑一变 cells 跟变、本闸按输入过期。"
        "补进本闸 code_deps 会让各册 row_segment_gate 整体过期（A31 11-19）",
    ("open_guji_cv.steps.seal_detect", "open_guji_cv.utils.image_io"): "只读图",
    ("open_guji_cv.gates.border_detect_gate", "open_guji_cv.utils.image_io"):
        "只读图：no_frame_skip 开且册配 ink（墨层书 raw 是二值图）时另读原图灰度判纯色页（cv#1821，缺省关，参数缺省不进 dump）；"
        "判纯色的阈值与 _no_frame 在本闸模块里，已进指纹",
    ("open_guji_cv.steps.seed_admit", "open_guji_cv.utils.image_io"): "只读图",
    ("open_guji_cv.steps.glyph_match", "open_guji_cv.clustering.sim_cnn"):
        "只在 sim_model 开时换精验（cv#1394，缺省 None＝关，参数缺省不进 dump，故关时产物逐字节不变，code_equiv 已证）；"
        "开着时权重 sha256＋sim_cnn 代码哈希经 sim_model_sha 进参数指纹，改 sim_cnn 照样判过期",
    ("open_guji_cv.steps.glyph_match", "open_guji_cv.clustering.lib_emb_cache"):
        "只缓存 sim_model 开时的整库嵌入到盘（cv#2764，CV3 冷启动提速）：命中读回的就是上次整库现算的那张表，逐位相同，故产物不变（走 code_equiv 登记 glyph_match 模块）；"
        "键含权重 sha、torch 版本与全部归一图字节，库或权重变了就现算；不进 code_deps，缓存代码改动不让各书判过期（sim_cnn 才进 sim_fingerprint，该模块不动）",
    ("open_guji_cv.steps.glyph_match", "open_guji_cv.steps.glyph_stages"):
        "只在 stages 开时跑库匹配之后的分段判定（cv#1589，缺省 None＝关，参数缺省不进 dump，故关时产物逐字节不变，code_equiv 已证）；"
        "开着时 glyph_stages、near_route、shape_stage、groups.methods、ids_online、registry 的代码哈希＋形近字组表＋终判组模板库"
        "经 stages_sha 进参数指纹，改这些模块照样判过期",
    ("open_guji_cv.steps.glyph_match", "open_guji_cv.steps.glyph_agree"):
        "只在 agree 开时算近邻一致度、按条件升档（cv#2359，CV3 Q1 第三期，缺省 None＝关，参数缺省不进 dump，故关时产物逐字节不变，"
        "已登 code_equiv）；开着时 glyph_agree 的代码哈希（＋skip_groups 时形近字组登记表哈希）经 agree_sha 进参数指纹，改它照样判过期",
    ("open_guji_cv.steps.glyph_match", "open_guji_cv.steps.glyph_openset"):
        "只在 open_set 开时跑 3a 库外反证（cv#2381，CV3 Q2，缺省 None＝关，参数缺省不进 dump，故关时产物逐字节不变，"
        "已登 code_equiv）；开着时 glyph_openset 的代码哈希＋r5 与向量包版本经 openset_sha 进参数指纹，改它照样判过期",
    ("open_guji_cv.steps.glyph_candidate", "open_guji_cv.hanzi.slices"):
        "只取库切片摘要（cv#2392，hanzi 拆仓线 V1a；缺省关的步，开着才填）：摘要的值经参数 `hanzi` 进指纹——读的那一片库内容一变摘要跟着变、这一步判过期；与接入版基线相同时不进参数 dump，故产物逐字节不变，已登 code_equiv（GM2 在脉经 1 的 12 页核过）。摘要算法定死、基线由 cv 测试 `test_hanzi_slices` 守着；补进 code_deps 会让组合代码指纹变（要走 SPLITS），不如不列",
    ("open_guji_cv.steps.context_rank", "open_guji_cv.hanzi.slices"):
        "只取库切片摘要（cv#2392，hanzi 拆仓线 V1a；缺省关的步，开着才填）：摘要的值经参数 `hanzi` 进指纹——读的那一片库内容一变摘要跟着变、这一步判过期；与接入版基线相同时不进参数 dump，故产物逐字节不变，已登 code_equiv（GM2 在脉经 1 的 12 页核过）。摘要算法定死、基线由 cv 测试 `test_hanzi_slices` 守着；补进 code_deps 会让组合代码指纹变（要走 SPLITS），不如不列",
    ("open_guji_cv.steps.glyph_analyzer", "open_guji_cv.hanzi.slices"):
        "只取库切片摘要（cv#2392，hanzi 拆仓线 V1a；缺省关的步，开着才填）：摘要的值经参数 `fuse_hanzi` 进指纹——读的那一片库内容一变摘要跟着变、这一步判过期；与接入版基线相同时不进参数 dump，故产物逐字节不变，已登 code_equiv（GM2 在脉经 1 的 12 页核过）。摘要算法定死、基线由 cv 测试 `test_hanzi_slices` 守着；补进 code_deps 会让组合代码指纹变（要走 SPLITS），不如不列（写了 fuse 才填；各书都没写 fuse，那条路径只靠构造与单测）",
    ("open_guji_cv.steps.row_segment", "open_guji_cv.seg.big_head"):
        "只在 big_head 开时把字典字头大字的相邻两格并成一格（cv#2726，GM1，缺省 False＝关，参数不进 dump，故关时产物逐字节不变，已登 code_equiv）；"
        "开着时参数 dump 带 big_head_rev（seg.big_head.BIG_HEAD_REV），改并格判据须升这个号才让开了的书判过期",
    ("open_guji_cv.steps.row_segment", "open_guji_cv.impl.keben.thin_strip"):
        "只在 thin_strip_fix 开时挪笔画分离字细条的格线（cv 36174959，CV2 12-09，缺省 False＝关、参数不进 dump，关时产物逐字节不变，"
        "已登 code_equiv 汉书 01 10 页）；开着时参数 dump 带 thin_strip_rev（impl.keben.thin_strip.THIN_STRIP_REV，CV2 12-09），改细条判据须升这个号才让开了的书判过期",
    ("open_guji_cv.steps.row_segment", "open_guji_cv.seg.lattice"):
        "只在 lattice 开时出逐线候选影子键 ColumnCells.lattice／lattice_n_hint（cv#2387，CV2 Q5 续，缺省 False＝关，参数不进 dump、键不落盘，"
        "故关时产物逐字节不变，已登 code_equiv）；开着时参数 dump 带 lattice_rev（seg.lattice.LATTICE_REV），改候选出法须升这个号才让开了的书判过期",
    ("open_guji_cv.steps.row_segment", "open_guji_cv.seg.end_absorb"):
        "只在 end_ink_absorb 开时把列首尾格框外紧邻连续墨并进格／框外整字打列旗（cv e85be10／ae3122a，WYG 汉书02线 P0-B，缺省 False＝关，参数缺省不进 dump，"
        "故关时产物逐字节不变，已登 code_equiv）；开着时参数 dump 带 end_ink_absorb_rev（seg.end_absorb.END_ABSORB_REV），改吸收判据须升这个号才让开了的书判过期",
    ("open_guji_cv.steps.column_warp", "open_guji_cv.seg.head_extend"):
        "只在 head_extend>0 时把抬头列窗口上界再上提（cv ae3122a，WYG 汉书02线 P0-B，缺省 0＝关，参数缺省被 pop 出 dump，故关时产物逐字节不变，已登 code_equiv）；"
        "开着时参数 dump 带 head_extend_rev（seg.head_extend.HEAD_EXTEND_REV，cv d114f75），改上提判据须升这个号才让开了的书判过期",
    ("open_guji_cv.steps.border_detect", "open_guji_cv.seg.ink_center"):
        "只在 col_ink_recenter>0 时按字墨重定网格模式淡界行（cv 8139204f，CV1，SGW 023 列窗偏移，缺省 0＝关，参数缺省被 pop 出 dump，故关时产物逐字节不变）；"
        "开着时 col_ink_recenter 的值进参数 dump，但 seg.ink_center 暂无修订号：改重定判据要手动判开着的书过期（已请 CV1 补 INK_CENTER_REV，补上后把这句改成引用它）",
    ("open_guji_cv.steps.seed_admit_shapes", "open_guji_cv.groups.stroke_veto"):   # cv #1911 起判官各遍搬进 seed_admit_shapes
        "只在 stroke_veto 开时跑笔画反向护栏（cv#1487，缺省空串＝关，参数缺省不进 dump，故关时产物逐字节不变，code_equiv 已证）；"
        "册开 stroke_veto 之前要把本模块并入该册指纹（随启用的 PR 补）",
    ("open_guji_cv.steps.seed_admit_shapes", "open_guji_cv.groups.wu_shape"):
        "只在 group_flow_wu_shape 开时跑嗚鳴刻形判法（cv#1509，缺省空串＝关，旧指纹不变）；开着时模型文件 sha256 经 \"ws\" 段进参数指纹。"
        "但 wu_shape 模块代码本身不进指纹（同类 rr_shape 在 code_deps 里）——开它的书（全唐文）改了这个模块要手动判过期，"
        "或随下次本来就要变 seed_admit code_hash 的 PR 把它补进 code_deps（A31 11-14 登记，已告知 A20）",
    ("open_guji_cv.steps.seed_admit_shapes", "open_guji_cv.groups.part_shape"):
        "只在 group_flow_part_shape 开时跑部件刻形判法（cv#1553，缺省空＝关，旧指纹不变）；开着时模型文件经 \"pt\" 段进参数指纹。"
        "模块代码本身不进指纹（同 wu_shape）——开它的书改了这个模块要手动判过期，或随下次本来就要变 seed_admit code_hash 的 PR 补进 code_deps（A31 11-15 登记）",
    ("open_guji_cv.steps.invert_detect", "open_guji_cv.utils.preclean"): "只解析预处理后的原图路径",
    ("open_guji_cv.steps.border_detect", "open_guji_cv.feedback.lookup"):
        "只读人裁逐列抬头（head-raise-columns）；裁决不进指纹、靠该页显式重跑生效，同 row_segment 读 manual-cells（#706）",
    ("open_guji_cv.gates.cut_gate", "open_guji_cv.gates.column_gate"):
        "只借 COLUMN_GATE_SPEC 的闸层次描述（GateSpec.levels），判据代码在 cut_gate 自己（cv #1872）",
    ("open_guji_cv.gates.cut_gate", "open_guji_cv.steps.column_geometry"):
        "只借拒收原因名常量 TABLE_COLUMN_REJECT；几何量经 column_geometry 产物读入，产物 sha 进上游指纹",
    ("open_guji_cv.steps.row_segment", "open_guji_cv.gold.store"):
        "只读人裁 manual-cells 分片里钉子的几何底 column_basis.geom（cv #1924 钉子护栏，_page_manual_geom）；"
        "裁决不进指纹、靠该页显式重跑生效，同 row_segment 经 feedback.lookup 读 manual-cells（#706）（CV1 11-26）",
    ("open_guji_cv.steps.row_segment", "open_guji_cv.seg.frame_types"):
        "只借 VLine 数据类把钉子几何底还原成边线、交给 _warpmap.ColumnMapper；不含算法，"
        "列图映射算式在 seg.warp（已在 row_segment code_deps）（CV1 11-26）",
    ("open_guji_cv.steps.row_segment", "open_guji_cv.steps.context_decide"):
        "只借 corpus_fingerprint 算整理本文件指纹（roster_ref_fingerprint 进参数指纹），不影响切分",
    ("open_guji_cv.steps.align_ref", "open_guji_cv.utils.ref_script"):
        "只决定读哪份整理本文件：简体占比≥2.5% 的整理本转繁后读临时副本，否则原路径原样返回（cv b4c5c261，CV4 12-21，用户令各书统一转繁）。"
        "转繁的结果经语料指纹进指纹（params_hooks._with_witness_fingerprint／_refs_key 取的就是 reference_path 解出的文件内容 sha），"
        "改映射表、阈值、保留字都会让转出的副本内容变、超阈的册判过期；繁体本路径与内容不变，指纹不动。"
        "补进 code_deps 会让各书 align_ref 整体过期（新模块要走 SPLITS 合回），而代码本身不决定产物、产物只随读到的文本变，不列",
}

#: 存量缺口（2026-10-23 普查）：搭车补，只减不加。
EXISTING_GAPS: dict[str, set[str]] = {
    "open_guji_cv.gates.column_gate": {
        f"{KEBEN}.jiazhu_split",
    },
    "open_guji_cv.steps.align_ref": {
        "open_guji_cv.clustering.align_eval",
        "open_guji_cv.steps.context_decide",
        "open_guji_cv.utils.cjk_compat",
        "open_guji_cv.variants",
    },
    "open_guji_cv.steps.cell_shrink": {
        "open_guji_cv.steps._warpmap",
        "open_guji_cv.steps.seed_admit",
    },
    "open_guji_cv.steps.column_crop": {
        "open_guji_cv.steps.column_warp",
    },
    "open_guji_cv.steps.context_decide": {
        "open_guji_cv.clustering.llm_context",
        "open_guji_cv.clustering.seeding",
        "open_guji_cv.clustering.variants",
        "open_guji_cv.steps.align_ref",
    },
    "open_guji_cv.steps.glyph_match": {
        "open_guji_cv.clustering.glyph_db",
        "open_guji_cv.clustering.near_shape",
        "open_guji_cv.clustering.seeding",
    },
    "open_guji_cv.steps.rare_candidates": {
        "open_guji_cv.clustering.glyph_fp",
        "open_guji_cv.steps.align_ref",
    },
    "open_guji_cv.steps.row_segment": {
        "open_guji_cv.feedback.lookup",
        "open_guji_cv.steps._warpmap",
        "open_guji_cv.steps.glyph_match",
    },
    "open_guji_cv.steps.row_segment_runs": {
        "open_guji_cv.steps._warpmap",
    },
    "open_guji_cv.steps.seed_admit": {
        "open_guji_cv.utils.ji_yi_si",
    },
}


def _imports(mod_name: str) -> set[str]:
    mod = importlib.import_module(mod_name)
    path = Path(inspect.getsourcefile(mod))
    pkg = mod_name if path.name == "__init__.py" else mod_name.rpartition(".")[0]
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names if a.name.startswith("open_guji_cv")}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = pkg.split(".")
                base = ".".join(parts[:len(parts) - node.level + 1] + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            if not base.startswith("open_guji_cv"):
                continue
            for a in node.names:                 # `from ..steps import align_ref` 这种拿的是子模块
                sub = f"{base}.{a.name}"
                out.add(sub if _is_pkg(base) and importlib.util.find_spec(sub) else base)
    return {m for m in out if m != mod_name and not m.startswith(_FRAMEWORK) and m != "open_guji_cv"}


def _is_pkg(name: str) -> bool:
    try:
        spec = importlib.util.find_spec(name)
    except ModuleNotFoundError:
        return False
    return bool(spec and spec.submodule_search_locations)


def _gaps() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for st in STEPS.values():
        m = type(st).__module__
        if not m.startswith("open_guji_cv."):    # 别的测试往 STEPS 里注册的假 Step（全量跑时才在）
            continue
        miss = {i for i in _imports(m) - set(st.spec.code_deps) if (m, i) not in NOT_IN_FP}
        if miss:
            out.setdefault(m, set()).update(miss)
    return out


def test_step_imports_are_fingerprinted_or_explained():
    new = {m: sorted(miss - EXISTING_GAPS.get(m, set())) for m, miss in _gaps().items()}
    new = {m: v for m, v in new.items() if v}
    assert not new, ("这些 Step import 的模块既不在 code_deps 也没登记理由（改了它产物照报新鲜）：\n"
                     + "\n".join(f"  {m}: {v}" for m, v in sorted(new.items())))


def test_existing_gaps_only_shrink():
    """补进 code_deps 或删了 import 之后，把对应条目从 EXISTING_GAPS 删掉，免得表里留死条目。"""
    cur = _gaps()
    stale = {m: sorted(v - cur.get(m, set())) for m, v in EXISTING_GAPS.items()}
    stale = {m: v for m, v in stale.items() if v}
    assert not stale, f"EXISTING_GAPS 里这些已经不缺了，删掉：{stale}"


#: 先登记、cv 那边还没合的条目：cv 未合前不查「还 import 着」，合进 cv dev 后从这里删掉（删了就照常查）
PENDING_CV: dict[tuple[str, str], str] = {
}


def test_not_in_fp_entries_are_live():
    for (m, i), why in NOT_IN_FP.items():
        assert why.strip()
        if (m, i) in PENDING_CV and i not in _imports(m):
            print(f"⚠ 跳过 {m} → {i}：登在 PENDING_CV（{PENDING_CV[(m, i)]}），当前 cv 里还没有；cv 发版后请删这条登记")
            continue
        assert i in _imports(m), f"{m} 已不 import {i}，删掉这条 NOT_IN_FP"
