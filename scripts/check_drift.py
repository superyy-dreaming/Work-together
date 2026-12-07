"""只读核对生产入口及完整版本；发现变化返回 2，状态未知返回 1。"""
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.common import ROOT, SOURCE
from scripts.package import DOCUMENT_FILES

REMOTE_PROBE = r'''
import hashlib,json,subprocess,sys
from pathlib import Path,PurePosixPath
expected=json.loads(sys.stdin.read())
services={name:subprocess.run(["systemctl","is-active",name],capture_output=True,text=True).stdout.strip()
          for name in (("mvp-platform","nginx","mvp-review") if expected.get("worker") else ("mvp-platform","nginx"))}
report={"services":services,"remote_python":sys.version.split()[0],"files":{}}
if expected["mode"]=="package":
    current=Path("/opt/mvp/current").resolve(strict=True)
    report["release"]=str(current)
    report["manifest_sha256"]=hashlib.sha256((current/"release-manifest.json").read_bytes()).hexdigest()
    for name in expected["files"]:
        path=PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or (path.parts[0]!="app" and name not in expected.get("document_allowlist", [])):
            raise ValueError("invalid baseline path")
        source=current/name
        report["files"][name]=hashlib.sha256(source.read_bytes()).hexdigest() if source.is_file() and not source.is_symlink() else None
    report["unexpected"]=[str(p.relative_to(current)) for folder in (current/"app", current/"docs") for p in folder.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith("._")
        and str(p.relative_to(current)) not in expected["files"]]
    report["unexpected"] += [p.name for p in current.iterdir() if p.is_file() and p.name not in expected["files"] and p.name != "release-manifest.json"]
else:
    report["files"]["app/server.py"]=hashlib.sha256(Path("/opt/mvp/server.py").read_bytes()).hexdigest()
pid=subprocess.check_output(["systemctl","show","mvp-platform","-p","MainPID","--value"],text=True).strip()
report["entry"]=None
if pid!="0":
    args=Path("/proc/"+pid+"/cmdline").read_bytes().split(b"\0")
    report["entry"]=next((x.decode() for x in args if x.endswith(b"/server.py")),None)
if expected.get("worker"):
    unit=Path("/etc/systemd/system/mvp-review.service")
    worker_pid=subprocess.check_output(["systemctl","show","mvp-review","-p","MainPID","--value"],text=True).strip()
    report["worker"]={"unit_sha256":hashlib.sha256(unit.read_bytes()).hexdigest(),"entry":None}
    if worker_pid!="0":
        args=Path("/proc/"+worker_pid+"/cmdline").read_bytes().split(b"\0")
        report["worker"]["entry"]=next((x.decode() for x in args if x.endswith(b"/worker.py")),None)
if expected.get("nginx"):
    site=Path("/etc/nginx/sites-enabled/mvp").resolve(strict=True)
    report["nginx"]={"path":str(site),"sha256":hashlib.sha256(site.read_bytes()).hexdigest()}
if expected.get("readme_link"):
    link=Path("/opt/mvp/README.md")
    report["readme_link"]=str(link.readlink()) if link.is_symlink() else None
print(json.dumps(report))
'''


def matches(expected: dict, actual: dict) -> bool:
    if (actual.get("files") != expected["files"]
            or actual.get("services") != ({"mvp-platform": "active", "nginx": "active", "mvp-review": "active"}
                                          if expected.get("worker") else {"mvp-platform": "active", "nginx": "active"})
            or actual.get("worker") != expected.get("worker")
            or actual.get("nginx") != expected.get("nginx")
            or actual.get("readme_link") != expected.get("readme_link")
            or actual.get("entry") != expected["entry"]):
        return False
    return expected["mode"] != "package" or (
        actual.get("release") == expected["release"]
        and actual.get("manifest_sha256") == expected["manifest_sha256"]
        and not actual.get("unexpected"))


def main() -> int:
    try:
        release_record = ROOT / "docs/source/production-release.json"
        if release_record.exists():
            expected = json.loads(release_record.read_text())
        else:
            baseline = json.loads((ROOT / "docs/source/production-baseline.json").read_text())
            expected = {"mode": "single", "files": {"app/server.py": baseline["sha256"]},
                        "entry": "/opt/mvp/server.py"}
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "bravo-hk",
             "python3 -c " + shlex.quote(REMOTE_PROBE)],
            input=json.dumps({**expected, "document_allowlist": list(DOCUMENT_FILES)}), capture_output=True, text=True, timeout=25, check=True,
        )
        actual = json.loads(result.stdout)
        report = {**actual,
            "candidate_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            "remote_matches_baseline": matches(expected, actual),
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["remote_matches_baseline"] else 2
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        print(f"核对失败，远端状态未知：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
