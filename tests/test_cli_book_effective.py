from guji_manager import cli_book_effective as be


def test_build_override_takes_layout_keys_and_params_not_run_override():
    doc = {
        "effective": {"period_prior": 188, "column_grid": True, "col_pitch": 236, "corpus": 9, "id": "001"},
        "source": {"period_prior": "册 yaml", "column_grid": "基础配置", "col_pitch": "运行覆盖"},
        "params_source": {
            "column_gate.max_raised_hint": {"value": 0, "layer": "套书缺省（quantangwen）"},
            "border_detect.grid_text_fit": {"value": True, "layer": "运行覆盖"},
            "seed_admit.book_lanes": {"value": {"a": 1}, "layer": "册 yaml"},
            "row_segment.layout_prior": {"value": "x.jsonl", "layer": "册 yaml"},
        },
    }
    ov = be.build_override(doc)
    assert ov == {"period_prior": 188, "column_grid": True,
                  "params": {"column_gate": {"max_raised_hint": 0}, "row_segment": {"layout_prior": "x.jsonl"}}}
