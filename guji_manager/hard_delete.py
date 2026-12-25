# -*- coding: utf-8 -*-
"""硬删人裁（events／text_decision）的统一入口检查（CV0 12-25）：没有「删单号」和「批准出处」就拒删，
删时把这两样连同原因一起写进作废记录（中心库 decision_void_log.reason／本地 u_void 留档）。

- 删单号：这次删除的编号（Jira 卡号、批名、或自动撤回的流程号），能回头查到是哪一次删的；
- 批准出处：谁在哪里同意删的（用户原话所在的卡／消息号、规则文档），不写人名以外的身份；
- 记录里**不写会员号、匿名号**：含 member:／anon:／匿名号 等字样的一律拒（写代称）。

演练（dry_run）不查。本模块只做检查与拼记录文本，不碰库。"""
from __future__ import annotations

import re

_ID_PAT = re.compile(r"(member|anon|匿名号|会员号)\s*[:：]", re.I)
#: 票行号（cr:i:…:<投票人号>~ts 里带投票人号）、裸的长数字／长十六进制号（会员号、匿名号的样子）：闸本身拒，不靠调用方自觉
_BARE_PAT = re.compile(r"(?<![A-Za-z0-9])cr:|(?<![0-9])[0-9]{9,}(?![0-9])|(?<![0-9a-fA-F])[0-9a-fA-F]{16,}(?![0-9a-fA-F])", re.I)
_EVT_PAT = re.compile(r"evt_[A-Za-z]{1,6}_[0-9a-f]{16,}")


class HardDeleteRefused(ValueError):
    """缺删单号或批准出处，或记录里带会员号：不删。"""


def _clean(name: str, v) -> str:
    s = str(v or "").strip()
    if len(s) < 3:
        raise HardDeleteRefused(f"硬删人裁必须给{name}（至少 3 个字）：没有{name}不删")
    s_chk = _EVT_PAT.sub("evt_x", s)                 # 事件号 evt_cf_<20 位十六进制>／evt_rv_… 是正常的删单号／出处，不当投票人号拒
    if _ID_PAT.search(s) or _BARE_PAT.search(s_chk):
        raise HardDeleteRefused(f"{name}里不能写会员号／匿名号／票行号（cr:…、长数字或长十六进制号；写条目号或代称）：{s[:40]}")
    return s


def record_text(reason, ticket, approval) -> str:
    """校验并拼出写进作废记录的原因：``原因｜删单 <号>｜批准 <出处>``。缺则抛 HardDeleteRefused。"""
    r = _clean("原因", reason)
    t = _clean("删单号", ticket)
    a = _clean("批准出处", approval)
    return f"{r}｜删单 {t}｜批准 {a}"
