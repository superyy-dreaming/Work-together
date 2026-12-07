"""按源码白名单打包；普通发布包必须通过全部测试，基线包禁止部署。"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.common import ROOT

STATIC_SUFFIXES = {".css", ".js", ".html", ".svg", ".png", ".webp", ".ico", ".woff2"}
PUBLIC_MARKDOWN = "app/static/muse-onboarding.md"
DOCUMENT_FILES = (
    "docs/cloud-sync-2026-12-07.md",
    "docs/account-unification.md",
    "docs/release-unification-2026-12-07.md",
    "docs/yara-unification-handoff.md",
    "docs/delivery-account-unification.md",
    'README.md',
    'AGENTS.md',
    'PRODUCT.md',
    'DESIGN.md',
    'docs/acceptance-and-verification.md',
    'docs/agent-filesystem.md',
    'docs/api-contract.md',
    'docs/backlog.md',
    'docs/console-wireframes.md',
    'docs/delivery-console.md',
    'docs/delivery-docs.md',
    'docs/delivery-governance.md',
    'docs/delivery-images.md',
    'docs/delivery.md',
    'docs/design-autonomy-and-review.md',
    'docs/image-tasks.md',
    'docs/index.md',
    'docs/muse-onboarding.md',
    'docs/release-2026-12-07-contact.md',
    'docs/release-2026-12-07-copy-config.md',
    'docs/release-2026-12-07.md',
    'docs/release-governance-2026-12-07.md',
    'docs/release-images-2026-12-07.md',
    'docs/release-docs-2026-12-07.md',
    'docs/runbook.md',
    'docs/testing.md',
    'docs/source/api-contract-baseline.md',
)



def source_files(root: Path) -> list:
    files = [path for path in (root / "app").glob("*.py") if not path.name.startswith(".")]
    if root / "app/server.py" not in files:
        raise ValueError("缺少应用入口 server.py")
    static = root / "app/static"
    if static.is_symlink():
        raise ValueError("静态目录不可为符号链接")
    if static.exists():
        for path in static.rglob("*"):
            if path.is_symlink():
                raise ValueError("资源不可包含符号链接")
            if path.is_file():
                if path.name.startswith("._") or path.name == ".DS_Store":
                    continue
                if (path.suffix not in STATIC_SUFFIXES and path.name != "LICENSE.txt" and path.relative_to(root).as_posix() != PUBLIC_MARKDOWN) or any(
                    part.startswith(".") for part in path.relative_to(static).parts
                ):
                    raise ValueError(f"资源不在发布白名单：{path.name}")
                files.append(path)
    for name in DOCUMENT_FILES:
        path = root / name
        if path.exists() or path.is_symlink():
            if any(parent.is_symlink() for parent in path.parents if parent != root and root in parent.parents):
                raise ValueError("文档目录不可为符号链接")
            files.append(path)
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise ValueError("源码不存在或为符号链接")
    return sorted(files)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-snapshot", action="store_true",
                        help="仅生成明确标记不可部署的基线归档，不绕过正式发布门槛")
    args = parser.parse_args()
    if not args.baseline_snapshot:
        if subprocess.run([sys.executable, str(ROOT / "scripts/check_docs.py")], cwd=ROOT).returncode:
            return 1
        result = subprocess.run([sys.executable, str(ROOT / "scripts/check.py")], cwd=ROOT)
        if result.returncode:
            print("发布被阻断：全部回归尚未通过", file=sys.stderr)
            return 1
        if subprocess.run([sys.executable, str(ROOT / "scripts/check_frontend.py")], cwd=ROOT).returncode:
            return 1
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                         text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT))
        if dirty and not args.baseline_snapshot:
            raise ValueError("正式发布必须来自干净的已提交版本")
        files = source_files(ROOT)
        manifest = {
            "commit": commit, "dirty": dirty, "baseline_snapshot": args.baseline_snapshot,
            "deployable": not args.baseline_snapshot,
            "node_compatibility": "requires_per_node_verification",
            "production_approved": False,
            "files": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in files},
        }
        directory = ROOT / ".local/releases"
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        destination = directory / f"{'baseline' if args.baseline_snapshot else 'release'}-{stamp}.tar.gz"
        with tarfile.open(destination, "x:gz") as archive:
            for path in files:
                archive.add(path, arcname=str(path.relative_to(ROOT)))
            raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
            info = tarfile.TarInfo("release-manifest.json")
            info.size = len(raw)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(raw))
        print(destination)
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"打包失败：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
