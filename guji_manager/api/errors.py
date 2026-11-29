"""错误码与退出码。

错误信息一律用代码里写死的文字，**不带**下游异常原文、地址、路径、令牌或调用方传来的值。
"""
from __future__ import annotations

#: 错误码 → (退出码, 缺省说明)
CODES: dict[str, tuple[int, str]] = {
    "internal_error": (1, "接口内部错误"),
    "invalid_request": (2, "命令行或请求文件不合法"),
    "unknown_operation": (2, "没有这个操作（用 describe 看全部操作）"),
    "invalid_params": (2, "参数不合法"),
    "credential_missing": (3, "缺只读令牌"),
    "credential_not_readonly": (3, "给的令牌不是只读角色"),
    "credential_rejected": (3, "令牌被拒绝"),
    "not_found": (4, "没有找到"),
    "config_error": (5, "连库配置有问题"),
    "dependency_missing": (5, "缺依赖（这个操作要装 open-guji-cv）"),
    "unsupported_backend": (5, "当前连库方式不支持这个操作"),
    "upstream_unavailable": (6, "数据服务暂时连不上，可以稍后重试"),
    "upstream_error": (6, "数据服务回了错误"),
}


class ApiError(Exception):
    def __init__(self, code: str, message: str | None = None, **details):
        self.code = code
        self.exit_code, default = CODES[code]
        self.message = message or default
        self.details = details
        super().__init__(self.message)

    def body(self) -> dict:
        out: dict = {"code": self.code, "message": self.message}
        if self.details:
            out["details"] = self.details
        return out
