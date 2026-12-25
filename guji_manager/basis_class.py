"""AI 级事件「依据类别」常量（payload.basis_class）：只看图闸（GM3）与「补依据」命令（GM4）共用这一份，别各写一套。

CV0 22:50Z 定稿（书线补依据写法）：字段 payload.basis_class 填类别、payload.basis 填一句说明和出处，有没有依据只看 basis_class。
六类：文意、全书固定写法、整理本同字、机器首选同字、机器测量、用户定口径。
- 前五类只对含义不同的字有效；例外：「机器测量」里过了 pair_clf 过关清单的分类器可用于同义异体。
- 「用户定口径」附原话出处，同义异体也有效。
- 整理本同字、机器首选同字由闸对着现行包再核、核不上不认；整理本同字只认同一个字（登记同义不算同字）。
- 整理本字由命令从包里取填 ref，不收手填。
"""
from __future__ import annotations

WENYI = "文意"
FIXED = "全书固定写法"
REF_SAME = "整理本同字"
MACHINE_SAME = "机器首选同字"
MEASURE = "机器测量"
USER_RULE = "用户定口径"

#: 六类全集（顺序固定）
ALL_CLASSES = (WENYI, FIXED, REF_SAME, MACHINE_SAME, MEASURE, USER_RULE)
#: 对同义异体对无效的类别（前五类里除「机器测量」过清单外；「用户定口径」有效）
NOT_FOR_SYNONYM_VARIANT = (WENYI, FIXED, REF_SAME, MACHINE_SAME)
#: 不必对包再核的类别（说明和出处照写，闸不核包）
NEEDS_QUOTE = (WENYI,)            # 文意要有引文
NEEDS_SOURCE = (USER_RULE,)       # 用户定口径要有出处（原话出处）


def valid_class(v) -> bool:
    return v in ALL_CLASSES
