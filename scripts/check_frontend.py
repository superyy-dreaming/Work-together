"""检查前端 ES module 语法并运行 Node 内置测试；仅在开发/打包时需要。"""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    node = shutil.which("node")
    if not node:
        print("缺少 Node.js，未完成前端语法检查", file=sys.stderr)
        return 1
    files = sorted((ROOT / "app/static").glob("*.js"))
    if not files:
        print("没有找到前端模块", file=sys.stderr)
        return 1
    for path in files:
        result = subprocess.run([node, "--input-type=module", "--check"],
                                input=path.read_text(), text=True, capture_output=True)
        if result.returncode:
            print(f"{path.name}:\n{result.stderr}", file=sys.stderr)
            return 1
    print(f"前端 ES module 语法：{len(files)} 个文件通过")
    tests = sorted((ROOT / "tests/frontend").glob("*.test.mjs"))
    if tests:
        result = subprocess.run([node, "--test", *(str(path) for path in tests)], cwd=ROOT)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
