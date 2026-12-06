"""只读核对服务器源码、运行状态和基线；发现变化返回 2。"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.common import ROOT, SOURCE


def main() -> int:
    baseline = json.loads((ROOT / "docs/source/production-baseline.json").read_text())
    command = (
        "sha256sum /opt/mvp/server.py; "
        "python3 --version; "
        "systemctl is-active mvp-platform nginx"
    )
    try:
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "bravo-hk", command],
            capture_output=True, text=True, timeout=25, check=True,
        )
        lines = result.stdout.strip().splitlines()
        remote = lines[0].split()[0]
        if not re.fullmatch(r"[0-9a-f]{64}", remote) or len(lines) != 4:
            raise ValueError("远端输出格式异常，不能判断 drift")
        report = {
            "baseline_sha256": baseline["sha256"],
            "remote_sha256": remote,
            "candidate_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            "remote_matches_baseline": remote == baseline["sha256"],
            "remote_python": lines[1], "services": lines[2:],
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["remote_matches_baseline"] else 2
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as error:
        print(f"核对失败，远端状态未知：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
