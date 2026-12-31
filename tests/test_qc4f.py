"""`guji_manager.qc4f` 纯逻辑单元测试（零外部依赖，兼容 unittest / pytest）。"""

from __future__ import annotations

import json
import unittest

from guji_manager.qc4f.d1 import _assert_read_only_sql
from guji_manager.qc4f.gates import evaluate_gates, flatten_metrics_for_gates
from guji_manager.qc4f.glyph_u_audit import (
    audit_glyph_instances,
    extract_u_from_raw,
    parse_vol_from_instance_id,
)
from guji_manager.qc4f.glyph_visual_audit import (
    blob_url_for_sha,
    classify_char_group,
    compute_loo_cosines,
    summarize_visual_clusters,
)
from guji_manager.qc4f.index_meta_audit import audit_index_meta, is_v1_or_higher
from guji_manager.qc4f.ref_diff_audit import classify_ref_candidates, diff_volume_streams
from guji_manager.qc4f.seg_defect_audit import audit_seg_defect_rows, check_bbox_flags


class TestQc4eSegDefect(unittest.TestCase):
    def test_bbox_flags(self) -> None:
        self.assertEqual(check_bbox_flags([200, 100, 90, 90]), [])
        flags = check_bbox_flags([32, 2204, 188, 173])
        self.assertIn("WIDE(188)", flags)
        self.assertIn("TALL(173)", flags)
        self.assertIn("LEFT_EDGE(32)", flags)
        self.assertIn("NARROW(41)", check_bbox_flags([1500, 100, 41, 77]))
        self.assertIn("SHORT(21)", check_bbox_flags([100, 100, 90, 21]))

    def test_audit_seg_defect_rows(self) -> None:
        defect_rows = [
            {"vol": "38", "cell_key": "180:2:21a", "u": "27065", "value": "二", "updated_at": "2026-12-28"},
            {"vol": "64", "cell_key": "90:9:20", "u": "14291", "value": "刪", "updated_at": "2026-12-28"},
            {"vol": "01", "cell_key": "88:5:21", "u": "1001", "value": "璜", "updated_at": "2026-12-28"},
            {"vol": "99", "cell_key": "28:6:2", "u": "4278", "value": "詞", "updated_at": "2026-12-28"},
            # 重复行应去重
            {"vol": "38", "cell_key": "180:2:21a", "u": "27065", "value": "二", "updated_at": "2026-12-27"},
        ]
        bt_by_vol = {
            "38": (
                {"by_u": {"27065": ("180:2:21a", "一")}, "by_key": {"180:2:21a": "一"}},
                {"180:2:21a": [1462, 2372, 80, 100]},
            ),
            "64": (
                {"by_u": {"14291": ("90:9:20", "刪")}, "by_key": {"90:9:20": "刪"}},
                {"90:9:20": [33, 2204, 180, 106]},
            ),
            "01": (
                {"by_u": {"1001": ("88:5:24", "璜")}, "by_key": {"88:5:24": "璜"}},
                {"88:5:24": [400, 500, 90, 95]},
            ),
            "99": (
                {"by_u": {}, "by_key": {}},
                {},
            ),
        }
        rows, metrics = audit_seg_defect_rows(defect_rows, bt_by_vol)
        self.assertEqual(metrics["dedup_cells"], 4)
        self.assertEqual(metrics["char_diff_cnt"], 1)
        self.assertEqual(metrics["key_moved_cnt"], 1)
        self.assertEqual(metrics["not_found_cnt"], 1)
        self.assertEqual(metrics["geom_flagged_cnt"], 1)
        by_u = {r.u: r for r in rows}
        self.assertEqual(by_u["27065"].status, "FOUND_CHAR_DIFF")
        self.assertEqual(by_u["1001"].status, "KEY_MOVED")
        self.assertEqual(by_u["4278"].status, "NOT_FOUND_IN_CURRENT")
        self.assertIn("LEFT_EDGE(33)", by_u["14291"].geom_flags)


class TestQc4eGlyphU(unittest.TestCase):
    def test_parse_vol_from_instance_id(self) -> None:
        self.assertEqual(parse_vol_from_instance_id("v2:vol05:146:1:20"), "05")
        self.assertEqual(parse_vol_from_instance_id("v2:vol91:12:3:4"), "91")
        self.assertEqual(parse_vol_from_instance_id("v2:04:77:7:11"), "04")
        self.assertEqual(parse_vol_from_instance_id("v2:7:1:2:3"), "07")
        self.assertEqual(parse_vol_from_instance_id("weird"), "")

    def test_extract_u_from_raw(self) -> None:
        self.assertEqual(extract_u_from_raw(json.dumps({"a": "1:1:1", "u": 6068})), "6068")
        self.assertIsNone(extract_u_from_raw(json.dumps({"a": "1:1:1"})))
        self.assertIsNone(extract_u_from_raw("not-json"))

    def test_audit_and_backfill_plan(self) -> None:
        instances = [
            # exact match via addr, missing u -> backfill candidate
            {"instance_id": "v2:vol06:39:3:12", "label": "易", "raw": json.dumps({"a": "39:3:12"}), "provenance": "auto"},
            # already has u and matches
            {"instance_id": "v2:vol06:39:3:13", "label": "後", "raw": json.dumps({"a": "39:3:13", "u": "6069"}), "provenance": "auto"},
            # stale + diff
            {"instance_id": "v2:vol02:108:7:18", "label": "巳", "raw": json.dumps({"a": "108:7:18", "u": "17527"}), "provenance": "human_stale_20260917"},
            # evicted -> ignored
            {"instance_id": "v2:vol02:1:1:1", "label": "X", "raw": "{}", "provenance": "auto"},
            # orphan
            {"instance_id": "v2:vol99:9:9:9", "label": "無", "raw": json.dumps({"a": "9:9:9"}), "provenance": "auto"},
        ]
        bt_index = {
            "06": {
                "by_u": {"6068": ("39:3:12", "易"), "6069": ("39:3:13", "後")},
                "by_key": {"39:3:12": ("6068", "易"), "39:3:13": ("6069", "後")},
            },
            "02": {
                "by_u": {"17527": ("108:7:18", "已")},
                "by_key": {"108:7:18": ("17527", "已")},
            },
        }
        _issues, metrics, plan = audit_glyph_instances(
            instances, bt_index, evicted_ids={"v2:vol02:1:1:1"}
        )
        self.assertEqual(metrics["active_instances"], 4)
        self.assertEqual(metrics["with_u_cnt"], 2)
        self.assertEqual(metrics["missing_u_cnt"], 2)
        self.assertEqual(metrics["label_diff_u_cnt"], 1)
        self.assertEqual(metrics["stale_prov_diff_cnt"], 1)
        self.assertEqual(metrics["missing_cell_cnt"], 1)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["u"], "6068")


class TestQc4eVisualAndRef(unittest.TestCase):
    def test_char_group_and_url(self) -> None:
        self.assertEqual(classify_char_group("易"), "CJK_BMP")
        self.assertEqual(classify_char_group("𤰞"), "EXT_B_TO_G")
        self.assertEqual(classify_char_group("○"), "NON_CJK_SYMBOL")
        self.assertEqual(
            blob_url_for_sha("ABCDEF1234"),
            "https://blob.open-guji.com/sha256/ab/abcdef1234.png",
        )

    def test_loo_cosine_outlier(self) -> None:
        # Three similar vectors and one orthogonal outlier
        items = {
            "易": [
                ("i1", [1.0, 0.0, 0.0]),
                ("i2", [0.99, 0.14, 0.0]),
                ("i3", [0.98, 0.20, 0.0]),
                ("bad", [0.0, 0.0, 1.0]),
            ]
        }
        sims = compute_loo_cosines([p[1] for p in items["易"]])
        self.assertGreater(sims[0], 0.85)
        self.assertEqual(round(sims[3], 4), 0.0)
        outliers, metrics = summarize_visual_clusters(items)
        self.assertEqual(metrics["outliers_lt_035"], 1)
        self.assertEqual(outliers[0]["instance_id"], "bad")
        self.assertEqual(outliers[0]["severity"], "SEVERE")

    def test_ref_diff_lacuna_and_rare(self) -> None:
        bt = "寓理於□後天因一事旋□篋笥撮"
        ref = "寓理於易後天因一事旋貯篋笥撮"
        meta = [(f"p:{i}", str(100 + i)) for i in range(len(bt))]
        cands, matched, total = diff_volume_streams("06", bt, ref, meta)
        self.assertEqual(total, len(bt))
        self.assertEqual(matched, len(bt) - 2)
        selected, summary = classify_ref_candidates(cands, rare_max_freq=3)
        self.assertEqual(summary["lacuna_recover_cnt"], 2)
        self.assertEqual(len(selected), 2)
        self.assertEqual({s["ref_char"] for s in selected}, {"易", "貯"})


class TestQc4eMetaAndGates(unittest.TestCase):
    def test_index_meta_audit(self) -> None:
        self.assertTrue(is_v1_or_higher("1.5.44"))
        self.assertFalse(is_v1_or_higher("0.7.12"))
        index_data = {
            "chapters": [
                {"file": "01", "text_version": "1.5.44", "proofing": True, "source_pack": None, "progress_vol": None},
                {"file": "05", "text_version": "1.4.3", "proofing": False, "source_pack": "p1", "progress_vol": "05"},
            ]
        }
        _issues, metrics = audit_index_meta(index_data, has_cv_proof_dir=True)
        self.assertEqual(metrics["v1_proofing_open_cnt"], 1)
        self.assertEqual(metrics["v1_proofing_open"], ["01"])
        self.assertEqual(metrics["missing_source_pack_cnt"], 1)
        self.assertEqual(metrics["missing_source_pack"], ["01"])
        self.assertTrue(metrics["cv_proof_leftover"])

    def test_gates_evaluation(self) -> None:
        flat = flatten_metrics_for_gates(
            seg_defect={"geom_flagged_cnt": 0, "char_diff_cnt": 0},
            glyph_u={"u_coverage_rate": 0.921, "label_diff_u_cnt": 103, "stale_prov_diff_cnt": 0},
            visual={"global_mean_loo_cosine": 0.9501, "blank_patches": 0, "outliers_lt_035": 0},
            ref4d={"lacuna_recover_cnt": 0},
            meta={"v1_proofing_open_cnt": 0, "cv_proof_leftover": False},
        )
        res = evaluate_gates(flat)
        self.assertEqual(res["overall"], "WARN")
        self.assertEqual(res["fail_keys"], [])
        self.assertEqual(res["warn_keys"], ["GLYPH_LABEL_DIFF_U_CNT"])

        flat["REF4D_LACUNA_RECOVER_CNT"] = 2
        res_fail = evaluate_gates(flat)
        self.assertEqual(res_fail["overall"], "FAIL")
        self.assertIn("REF4D_LACUNA_RECOVER_CNT", res_fail["fail_keys"])

    def test_d1_read_only_guard(self) -> None:
        _assert_read_only_sql("SELECT 1")
        _assert_read_only_sql("  WITH t AS (SELECT 1) SELECT * FROM t")
        for bad in ("UPDATE glyph_instances SET raw='{}'", "DELETE FROM verdicts", "INSERT INTO x VALUES (1)"):
            with self.assertRaises(ValueError):
                _assert_read_only_sql(bad)


if __name__ == "__main__":
    unittest.main()
