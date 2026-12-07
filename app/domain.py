"""跨模块的输入校验和错误契约。"""
class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


def text(data: dict, key: str, maximum: int, *, optional: bool = False) -> str:
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > maximum:
        raise ApiError(400, "invalid_field", f"{key} 必须是长度不超过 {maximum} 的文本")
    if not optional and not value.strip():
        raise ApiError(400, "required_field", f"请填写 {key}")
    return value.strip() if key != "result" else value


def account_name(data: dict) -> str:
    value = text(data, "account", 128)
    if value.startswith("__") or any(ord(char) < 32 for char in value):
        raise ApiError(400, "invalid_account", "账号名包含保留名称或控制字符")
    return value
