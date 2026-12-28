"""测试用：造一份允许变空表并让 GUJI_BLANK_OK_TABLE 指向它。"""
HEAD = "书\tws\t册\tu\t格号\t书文现字\t依据\t事件号\t看图人\t日期(洛杉矶)\t状态\t备注\n"


def make(monkeypatch, tmp_path, rows):
    """rows: [(ws, 册, u, 状态)]"""
    p = tmp_path / "允许变空表.tsv"
    p.write_text("# 测试\n" + HEAD + "".join(f"x\t{w}\t{v}\t{u}\t1:1:1\t甲\t看图\tevt\t人\t12-28\t{st}\t\n" for w, v, u, st in rows), encoding="utf-8")
    monkeypatch.setenv("GUJI_BLANK_OK_TABLE", str(p))
    return p
