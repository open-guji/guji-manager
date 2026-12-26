"""整列切字模型 ColNet：一列原图 → 每个字的上下边（整字／夹注右行 a／夹注左行 b）。CV2 训练，只做推理。

权重按 sha256 存 R2（键同 `ops/model_upload.EXT`），第一次用时取进本机图缓存；成绩与短板见 ai-team
`domain/CV/A22/重新规划切分-1222/第五版显卡版结论-1224/`。要 torch（同识字环境）；本模块顶层不 import torch。
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

#: 版本 → 权重 sha256。换版在这里加一行，并先 `upload()` 传进 R2。
#: 默认仍用 `g5`，待盲比与复验通过后再切默认；g6 / g6b 实验报告见 ai-team
#: `domain/CV/A22/切字模型交接-1225/g6与g6b完整实验报告与R2归档-2026-12-26.md`。
WEIGHTS = {
    "g5": "fb3f286ed2d84bce148a8ce0a07dd785984f8dbf14eac2ea8178ade087fe7cdf",
    "g4": "7894694206ed9c217b397276e098129bde6ed277d8ae11bd3e0f852b12c32f27",
    "g6": "ff1ed84279e2f48135acf00b923506035862aa17853bdc21eae99049fa3d95d9",
    "g6b": "b536f5f0e801e655f2976b89e08b379212e238475574bc0a3bb3004c7c03b007",
}
WIDTH = 72            # 列图缩到这么宽进模型
_PEN_SWITCH = 9.0     # 整字段与夹注段互换一次的罚分
_LAM = 12.0           # 格高偏离本列中位的罚分系数
#: 矮格罚分封顶，免得「一」被并进邻字。原来是 8，约等于一条很确定的界线，界线稍弱的「一」仍会并进上一字或下一字；
#: 12-25 在训练料上改成 4（第五版并进邻字的「一」113→12，1,500 列旧料全对的列数不变），数见 ai-team `第六版增量-1225/`。
_CAP = 4.0
_MIN_HALF = 4         # 夹注格最少几个时间步（一步＝列图 4 像素）


class WeightsMissing(RuntimeError):
    """取不到模型权重；文字就是原因。"""


def weights_path(model: str = "g5") -> Path:
    """权重文件在哪；`GUJI_COLNET_WEIGHTS` 指定文件就用它（试新权重用），否则按 sha 从 R2 取。"""
    if os.environ.get("GUJI_COLNET_WEIGHTS"):
        return Path(os.environ["GUJI_COLNET_WEIGHTS"])
    if model not in WEIGHTS:
        raise WeightsMissing(f"没有模型 {model}；有：{'、'.join(WEIGHTS)}")
    from ._cv import BlobCache, WorkerSource
    from .ops.model_upload import EXT
    cache, sha = BlobCache(), WEIGHTS[model]
    if not cache.has(sha):
        cache.ensure(WorkerSource(), [sha], ext=EXT)
    if not cache.has(sha):
        raise WeightsMissing(f"R2 里没有 {model} 的权重（sha {sha[:12]}）")
    return cache.path(sha)


def upload(model: str, path: Path) -> dict:
    """把一版权重传进 R2；文件 sha 必须与 `WEIGHTS` 登记的一致。"""
    import hashlib

    from .datastore.r2 import upload_files
    from .ops.model_upload import EXT
    sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if sha != WEIGHTS.get(model):
        raise ValueError(f"{path} 的 sha 是 {sha[:12]}，与登记的 {model} 不同，不传")
    return upload_files({sha: Path(path)}, bucket="main", ext=EXT)


def norm(gray: np.ndarray) -> np.ndarray:
    """列图灰度 → 模型输入：墨≈1、纸≈0，按本列明暗拉伸。"""
    g = np.asarray(gray, np.float32)
    lo, hi = np.percentile(g[::2, ::2], [2, 85])
    return np.clip((hi - g) / max(30.0, float(hi - lo)), -0.3, 1.3).astype(np.float32)


def _build(ch: int, w: int, n: int):
    import torch.nn as nn
    import torch.nn.functional as F

    class Res1(nn.Module):
        def __init__(self, c, d):
            super().__init__()
            self.a = nn.Conv1d(c, c, 3, padding=d, dilation=d)
            self.b = nn.Conv1d(c, c, 1)
            self.n = nn.BatchNorm1d(c)

        def forward(self, x):
            return x + self.b(F.relu(self.n(self.a(x))))

    def block(i, o, st):
        return nn.Sequential(nn.Conv2d(i, o, 3, stride=st, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU())

    class ColNet(nn.Module):
        """(1,1,H,72) → (1,6,H/4)：占用 整字/a/b、界线 整字/a/b 的 logit。属性名就是权重里的键，不能改。"""

        def __init__(self):
            super().__init__()
            a, b, c, d = 16 * w, 32 * w, 48 * w, 64 * w
            self.c = nn.Sequential(block(1, a, 2), block(a, b, 2), block(b, b, 1), block(b, c, (1, 2)),
                                   block(c, c, 1), block(c, d, (1, 2)))
            self.p = nn.Conv1d(d * 5, ch, 1)
            self.r = nn.Sequential(*[Res1(ch, q) for q in (1, 2, 4, 8, 16) * n])
            self.o = nn.Conv1d(ch, 6, 1)

        def forward(self, x):
            z = self.c(x)
            b, c, h, w_ = z.shape
            return self.o(self.r(F.relu(self.p(z.permute(0, 1, 3, 2).reshape(b, c * w_, h)))))

    return ColNet()


def load(model: str = "g5"):
    """→ `predict(gray) -> [(kind, y0, y1)]`；kind＝char／a／b，y 是传入图的像素。"""
    import torch
    d = torch.load(weights_path(model), map_location="cpu", weights_only=True)
    net = _build(d["ch"], d["w"], d["n"]) if "state" in d else _build(128, 1, 2)
    net.load_state_dict(d.get("state", d))
    net.eval()

    def predict(gray: np.ndarray) -> list[tuple[str, float, float]]:
        import cv2
        k = WIDTH / gray.shape[1]
        g = norm(cv2.resize(gray, (WIDTH, max(8, int(gray.shape[0] * k))), interpolation=cv2.INTER_AREA))
        h = len(g) // 8 * 8
        with torch.no_grad():
            logit = net(torch.from_numpy(g[:h][None, None]))[0].numpy()
        return [(q, a / k, b / k) for q, a, b in decode(logit)]

    return predict


def _track(occ: np.ndarray, edge: np.ndarray, lo: int, hi: int, h: float | None = None) -> list[tuple[int, int]]:
    """一条轨上的半马尔可夫切分：每格得分＝格内占用＋两端界线，给了 h 再按格高偏离软罚。"""
    n = len(occ)
    cum = np.concatenate([[0], np.cumsum(occ)])
    e = np.append(edge, edge[-1])
    best, back = np.zeros(n + 1), np.full(n + 1, -1)
    ln = np.arange(0, hi + 1).astype(float)
    pen = np.zeros(hi + 1)
    if h:
        pen = _LAM * np.log(np.maximum(ln, 1) / h) ** 2
        pen = np.where(ln < h, np.minimum(pen, _CAP), pen)
    for j in range(1, n + 1):
        best[j] = best[j - 1]
        a, z = max(0, j - hi), j - lo + 1
        if z > a:
            v = best[a:z] + 0.5 * e[a:z] - cum[a:z] - pen[j - np.arange(a, z)]
            k = int(np.argmax(v))
            s = v[k] + cum[j] + 0.5 * e[j]
            if s > best[j]:
                best[j], back[j] = s, a + k
    out, j = [], n
    while j > 0:
        if back[j] >= 0 and best[j] > best[j - 1]:
            out.append((int(back[j]), j))
            j = int(back[j])
        else:
            j -= 1
    return out[::-1]


def decode(logit: np.ndarray) -> list[tuple[str, float, float]]:
    """(6,T) logit → [(kind, y0, y1)]，72 宽列图像素；两端矮格按本列中位格高补白边。"""
    lg = np.clip(logit, -8, 8)
    jz = np.maximum(lg[1], lg[2])
    d = np.clip(lg[0], -5, 5) - np.clip(jz, -5, 5)      # 整字段／夹注段两态维特比，免得夹注里跳出一个整字
    n, f, j = len(d), 0.0, 0.0
    bf, bj = np.zeros(n, bool), np.zeros(n, bool)
    for i in range(n):
        nf, nj = max(f, j - _PEN_SWITCH), max(j, f - _PEN_SWITCH)
        bf[i], bj[i] = j - _PEN_SWITCH > f, f - _PEN_SWITCH > j
        f, j = nf + d[i] / 2, nj - d[i] / 2
    st, full = f >= j, np.zeros(n, bool)
    for i in range(n - 1, -1, -1):
        full[i] = st
        if bf[i] if st else bj[i]:
            st = not st
    occ_f, occ_a, occ_b = np.where(full, lg[0], -8.0), np.where(~full, lg[1], -8.0), np.where(~full, lg[2], -8.0)
    tf = _track(occ_f, lg[3], 4, 50)
    if len(tf) > 2:
        tf = _track(occ_f, lg[3], 3, 50, float(np.median([b - a for a, b in tf])))
    ta, tb = _track(occ_a, lg[4], _MIN_HALF, 24), _track(occ_b, lg[5], _MIN_HALF, 24)
    hs = [b - a for a, b in ta + tb]
    if len(hs) > 2:
        h = float(np.median(hs))
        ta, tb = _track(occ_a, lg[4], 2, 24, h), _track(occ_b, lg[5], 2, 24, h)
    cells = sorted([("char", a * 4, b * 4) for a, b in tf] + [("a", a * 4, b * 4) for a, b in ta]
                   + [("b", a * 4, b * 4) for a, b in tb], key=lambda c: c[1])
    return _pad_short(cells)


def _pad_short(cells: list[tuple[str, float, float]]) -> list[tuple[str, float, float]]:
    out = []
    for kind in ("char", "a", "b"):
        t = [list(c) for c in cells if c[0] == kind]
        if not t:
            continue
        h = float(np.median([c[2] - c[1] for c in t]))
        oth = [c for c in cells if (c[0] != kind if kind == "char" else c[0] == "char")]
        for i, c in enumerate(t):
            up = max([q[2] for q in t[:i]] + [q[2] for q in oth if q[2] <= c[1] + 3] + [0])
            dn = min([q[1] for q in t[i + 1:]] + [q[1] for q in oth if q[1] >= c[2] - 3] + [1e9])
            lack = h - (c[2] - c[1])
            if lack > 0:
                fu, fd = max(0, c[1] - up), max(0, dn - c[2])
                if fu > 2 and fd <= 2:
                    c[1] -= min(lack, fu)
                elif fd > 2 and fu <= 2:
                    c[2] += min(lack, fd)
                elif fu > 2:
                    c[1] -= min(lack / 2, fu)
                    c[2] += min(lack / 2, fd)
            out.append(tuple(c))
    return sorted(out, key=lambda c: c[1])


def _norm_cuts(cuts: list[tuple[str, float, float]]) -> list[tuple[str, float, float]]:
    return sorted(((str(k), float(y0), float(y1)) for k, y0, y1 in cuts), key=lambda c: (c[0], c[1], c[2]))


def _cuts_match(a: list[tuple[str, float, float]], b: list[tuple[str, float, float]], tol_px: float) -> bool:
    return len(a) == len(b) and all(
        qa == qb and abs(ya0 - yb0) <= tol_px and abs(ya1 - yb1) <= tol_px
        for (qa, ya0, ya1), (qb, yb0, yb1) in zip(a, b)
    )


def dual_consensus(
    cuts_a: list[tuple[str, float, float]],
    cuts_b: list[tuple[str, float, float]],
    ref_cuts: list[tuple[str, float, float]] | None = None,
    tol_px: float = 8.0,
) -> dict:
    """比较两版 ColNet 输出（如 `g6` 与 `g6b`），区分「双模共识分歧」与「单模弱分歧」。

    - 未传 `ref_cuts`：只判两版是否一致，`status` 为 `"agree"` 或 `"model_split"`。
    - 传入 `ref_cuts`（现行切线）：
      - `"agree"`：两版彼此一致，且两版均与现行一致；
      - `"strong_disagree"`：两版彼此一致，且两版均与现行不一致（强信号，优先复审/看图）；
      - `"weak_disagree"`：两版彼此分歧或仅一版与现行不一致（弱信号，单模噪声可能性高）。
    """
    na, nb = _norm_cuts(cuts_a), _norm_cuts(cuts_b)
    models_agree = _cuts_match(na, nb, tol_px)
    a_vs_ref = b_vs_ref = None
    if ref_cuts is None:
        nr = None
        status = "agree" if models_agree else "model_split"
    else:
        nr = _norm_cuts(ref_cuts)
        a_vs_ref = _cuts_match(na, nr, tol_px)
        b_vs_ref = _cuts_match(nb, nr, tol_px)
        if models_agree and a_vs_ref and b_vs_ref:
            status = "agree"
        elif models_agree and not a_vs_ref and not b_vs_ref:
            status = "strong_disagree"
        else:
            status = "weak_disagree"

    max_edge_diff = None
    if len(na) == len(nb) and all(qa == qb for (qa, _, _), (qb, _, _) in zip(na, nb)):
        max_edge_diff = max(
            (max(abs(ya0 - yb0), abs(ya1 - yb1)) for (_, ya0, ya1), (_, yb0, yb1) in zip(na, nb)),
            default=0.0,
        )
    return {
        "status": status,
        "models_agree": models_agree,
        "strong": status == "strong_disagree",
        "weak": status == "weak_disagree",
        "a_matches_ref": a_vs_ref,
        "b_matches_ref": b_vs_ref,
        "count_a": len(na),
        "count_b": len(nb),
        "count_ref": None if nr is None else len(nr),
        "max_edge_diff": max_edge_diff,
    }
