"""测试共用的小工具（深度清理二期 12-07）：多个测试文件各抄一份、函数体逐字相同的 helper 收在这里。

用法：``from _helpers.git import git, commit``、``from _helpers.img import rect_png``。
tests/ 没有 ``__init__.py``，靠 tests/conftest.py 把 tests/ 放进 sys.path（pytest 默认 prepend 导入也会放），
所以顶层、子目录（含 from_cv/）的测试都能这样导入；``-n auto`` 时每个 worker 照样先加载 conftest。
各文件形状不一的 ``_ev``／``_cell``／``_page`` 不往这里收。
"""
