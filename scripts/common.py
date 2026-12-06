"""加载原始应用并隔离配置。仅使用 Python 3.10+ 标准库。"""
import importlib.util
import os
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "app" / "server.py"
CONFIG_KEYS = ("MVP_DB", "EXEC_TOKEN", "POLL_HANDLE", "PORT", "LEGACY_ACCOUNT")


def load_app(database: Path, token: str, handle: str, port: int = 0,
             legacy_account: str = "") -> ModuleType:
    """在导入前显式覆盖全部应用配置，导入后恢复调用者环境。"""
    previous = {key: os.environ.get(key) for key in CONFIG_KEYS}
    os.environ.update({
        "MVP_DB": str(database), "EXEC_TOKEN": token,
        "POLL_HANDLE": handle, "PORT": str(port), "LEGACY_ACCOUNT": legacy_account,
    })
    try:
        spec = importlib.util.spec_from_file_location("isolated_mvp", SOURCE)
        if spec is None or spec.loader is None:
            raise RuntimeError("无法加载应用源码")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
