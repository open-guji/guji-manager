"""各模块之间传的数据（W0 契约）。字段只增不改；改字段先在本线说一声。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Trigger:
    """一条触发：某事件让某册某页从某步起要重算（设计第三节表）。"""
    book: str                 # 书 id（中心库工作区的书 id，如 995ejelvk0）
    vol: str                  # 册号（照中心库写法）
    page: int
    step: str                 # 最早重算步：border_detect／row_segment／char_decide／context_decide …
    kind: str                 # 事件类：manual_cells／pin_state／ruling／ctx_ruling／book_yaml_page_key
    rev: int                  # 事件入库 rev
    event_id: str | None = None
    force: bool = False       # 钉状态不进指纹，要 force


@dataclass
class Recipe:
    """照抄现行 main 的配方（设计 4.2）。"""
    vol: str
    main_label: str
    source_job: int | None            # 产出现行 main 的任务单号；None＝回取不了
    cv: str | None = None             # cv 提交（40 位）
    override: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    book_code: str | None = None      # k<N>@<sha>
    manager_min: str | None = None
    problems: list[str] = field(default_factory=list)   # 预检不过的理由；非空＝不交单
    # —— 以下 W2 加（12-04，会话①；只增不改）——
    pipeline: str | None = None       # 管线 id（照抄产出单；交单要它）
    main_at: str | None = None        # 这个 main 指针的 UTC 时刻（20261202T193330Z）
    versions: dict = field(default_factory=dict)        # 包 manifest 的 versions 原样
    notes: list[str] = field(default_factory=list)      # 只提示、不挡交单


@dataclass
class PlannedJob:
    """一册一单（合批后）。"""
    book: str
    vol: str
    pages: list[int]
    step_from: str
    force: bool
    recipe: Recipe
    triggers: list[Trigger]
    rev_from: int
    rev_to: int

    def ok(self) -> bool:
        return not self.recipe.problems and self.recipe.source_job is not None


@dataclass
class GateResult:
    name: str                 # purity／pins／seg／scope／uid／voids／pending
    ok: bool
    reason: str = ""
    data: dict = field(default_factory=dict)
