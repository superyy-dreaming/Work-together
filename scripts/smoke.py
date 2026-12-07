"""只执行公开 GET；不会派单、验收或查询真实凭据。"""
import argparse
import json
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:18180")
    args = parser.parse_args()
    origin = args.url.rstrip("/")
    parsed = urlsplit(origin)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path):
        parser.error("--url 必须是不含凭据、路径、查询参数的 HTTP(S) origin")
    opener = build_opener(ProxyHandler({}))
    for path in ("/", "/api/task-definition"):
        with opener.open(origin + path, timeout=10) as response:
            content = response.read()
            if response.status != 200:
                raise RuntimeError("HTTP 状态异常")
            if path == "/":
                if "算力共享平台" not in content.decode("utf-8"):
                    raise RuntimeError("页面内容不符合预期")
            else:
                definition = json.loads(content)
                if (definition.get("task_types") != ["整理", "摘要", "改写", "生图"]
                        or definition.get("image_protocol") != 1
                        or definition.get("fields") != ["title", "details", "assignee"]):
                    raise RuntimeError("任务定义缺失既有字段或生图协议")
            print(f"PASS GET {path}")


if __name__ == "__main__":
    main()
