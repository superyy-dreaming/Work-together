"""校验接入文档同源、仓库链接、公开内容边界及现行维护入口。"""
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.build_docs import ROOT, SOURCE, PUBLIC, PAGE, build
from scripts.package import DOCUMENT_FILES


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids = [], set()
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get('id'):
            self.ids.add(values['id'])
        if tag == 'a' and values.get('href'):
            self.links.append(values['href'])


def resolve_link(root, origin, link):
    parsed = urlsplit(link)
    if parsed.scheme and parsed.netloc != 'ifif.1mindtech.com':
        return None
    path = unquote(parsed.path)
    if path.startswith('/static/'):
        target = root / 'app' / path.lstrip('/')
    elif path == '/':
        return None  # 应用hash路由，非HTML锚点。
    elif parsed.scheme:
        return None
    elif path:
        target = (origin.parent / path).resolve()
    else:
        target = origin
    if not target.is_file():
        raise ValueError(f'{origin.relative_to(root)} 链接目标不存在：{link}')
    if parsed.fragment and target.suffix == '.html':
        page = Links()
        page.feed(target.read_text())
        if parsed.fragment not in page.ids:
            raise ValueError(f'{origin.relative_to(root)} HTML锚点不存在：{link}')
    return target


def public_content_check(value):
    patterns = [r'/opt/mvp(?:/|\b)', r'bravo-hk', r'[A-Z0-9._%+-]+@(?:1mindtech\.com|be-my\.love)',
                r'/poll/[a-f0-9]{24,}', r'(?:exec_token|review_token|publisher_token)["\s:=]+[a-f0-9]{32,}']
    if any(re.search(pattern, value, re.I) for pattern in patterns):
        raise ValueError('公开接入说明含内部运维信息或疑似真实凭据，请人工核对')


def check(root=ROOT):
    root = root.resolve()
    build(root, check=True)
    for name in DOCUMENT_FILES:
        if not (root / name).is_file():
            raise ValueError('白名单文档缺失：' + name)
    docs = [root / n for n in DOCUMENT_FILES]
    for origin in docs:
        text = re.sub(r'```.*?```', '', origin.read_text(), flags=re.S)
        for link in re.findall(r'\[[^\]]*\]\(([^)]+)\)', text):
            resolve_link(root, origin, link.strip('<>'))
    for path in (SOURCE, PUBLIC, PAGE, Path('app/static/integration.html')):
        public_content_check((root / path).read_text())
    for name in ('app/static/muse-onboarding.html', 'app/static/integration.html'):
        origin = root / name
        links = Links()
        links.feed(origin.read_text())
        for link in links.links:
            resolve_link(root, origin, link)
    source = (root / SOURCE).read_text()
    required = ['提醒模式', '申请自主模式', 'poll_interval=30', '60秒', '24小时', 'already_claimed=true',
                'pending_acceptance', 'attempt_id', 'epoch', '4 MiB', '6 MiB', 'image_protocol=1',
                '同范围', '不是转移']
    for term in required:
        if term not in source:
            raise ValueError('接入指南缺少关键流程说明：' + term)
    print(f'文档检查通过：{len(docs)}份内部文档，同源网页/下载、链接与公开边界')


if __name__ == '__main__':
    try:
        check()
    except (ValueError, OSError) as error:
        print('文档检查失败：' + str(error), file=sys.stderr)
        raise SystemExit(1)
