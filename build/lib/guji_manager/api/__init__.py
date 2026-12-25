"""`guji-manager api`：给插件调用的 JSON 接口（现只有读操作）。用法见 `doc/参考/api只读接口.md`。

    cli.py     命令行、请求文件、返回格式、stdout 只出一个 JSON
    ops.py     操作白名单：参数定义、校验、各操作的取数
    access.py  只读凭据与只读连接（不走 databases.toml 的令牌回退顺序）
    errors.py  错误码与退出码
"""

#: 接口版本：返回里的 ``api_version``。只加字段、加操作不升；删改字段含义或错误码时升。
API_VERSION = 1
