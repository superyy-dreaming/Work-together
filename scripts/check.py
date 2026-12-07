"""独立运行基线、缺陷回归或准备工具测试；真实失败返回非零。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys
import unittest

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.common import ROOT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("baseline", "regressions", "reliability", "tooling", "review", "autonomy", "images", "docs", "unification", "all"),
                        default="all")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    groups = ("baseline", "regressions", "reliability", "tooling", "review", "autonomy", "images", "docs", "unification") if args.suite == "all" else (args.suite,)
    suite = unittest.TestSuite()
    empty_groups = []
    for group in groups:
        discovered = unittest.defaultTestLoader.discover(
            str(ROOT / "tests"), pattern=f"test_{group}.py", top_level_dir=str(ROOT))
        if discovered.countTestCases() == 0:
            empty_groups.append(group)
        suite.addTests(discovered)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    success = bool(result.wasSuccessful() and result.testsRun > 0
                   and not result.skipped and not result.expectedFailures and not empty_groups)
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(), "suite": args.suite,
        "tests": result.testsRun, "success": success,
        "failures": [test.id() for test, _ in result.failures],
        "errors": [test.id() for test, _ in result.errors],
        "skipped": len(result.skipped),
        "expected_failures": len(result.expectedFailures), "empty_groups": empty_groups,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    if result.skipped or result.expectedFailures or empty_groups:
        print("检查未通过：不接受跳过、预期失败或空测试组", file=sys.stderr)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
