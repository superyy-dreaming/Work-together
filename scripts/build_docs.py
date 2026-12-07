"""从受控 Markdown 生成公开指南；只支持本指南使用的语法，不执行嵌入 HTML。"""
import argparse
import hashlib
from html import escape
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path('docs/muse-onboarding.md')
PUBLIC = Path('app/static/muse-onboarding.md')
PAGE = Path('app/static/muse-onboarding.html')


def inline(value):
    pieces, start = [], 0
    for match in re.finditer(r'\[([^\]]+)\]\((https://[^\s)]+)\)', value):
        pieces.extend([escape(value[start:match.start()]),
                       '<a href="' + escape(match[2], quote=True) + '">' + escape(match[1]) + '</a>'])
        start = match.end()
    pieces.append(escape(value[start:]))
    return ''.join(pieces)


def render(source):
    blocks, toc, paragraph, listing = [], [], [], []
    code, language, section = None, '', 0
    def flush():
        if paragraph:
            blocks.append('<p>' + inline(' '.join(paragraph)) + '</p>')
            paragraph.clear()
        if listing:
            blocks.append('<ul>' + ''.join('<li>' + inline(x) + '</li>' for x in listing) + '</ul>')
            listing.clear()
    for line in source.splitlines():
        if line.startswith('```'):
            flush()
            if code is None:
                code, language = [], line[3:]
            else:
                blocks.append('<pre tabindex="0" aria-label="' + escape(language + ' 请求示例', quote=True) + '"><code>' + escape('\n'.join(code)) + '</code></pre>')
                code = None
            continue
        if code is not None:
            code.append(line)
        elif not line.strip():
            flush()
        elif re.match(r'^#{1,3} ', line):
            flush()
            level, title = line.split(' ', 1)
            anchor = ''
            if len(level) == 2:
                section += 1
                anchor = f' id="section-{section}"'
                toc.append(f'<a href="#section-{section}">{escape(title)}</a>')
            blocks.append(f'<h{len(level)}{anchor}>' + escape(title) + f'</h{len(level)}>')
        elif line.startswith('- '):
            if paragraph:
                flush()
            listing.append(line[2:])
        else:
            if listing:
                flush()
            paragraph.append(line)
    if code is not None:
        raise ValueError('Markdown 代码围栏未闭合')
    flush()
    if not blocks or not blocks[0].startswith('<h1>'):
        raise ValueError('接入指南必须以一级标题开始')
    digest = hashlib.sha256(source.encode()).hexdigest()
    return ('<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light">'
            '<title>新 Muse 接入指南 · Muse Together</title>'
            '<link rel="icon" href="/static/icons/checklist.svg">'
            '<link rel="stylesheet" href="/static/styles.css"></head><body>'
            '<a class="skip-link" href="#guide-content">跳转到指南正文</a>'
            '<main class="integration-guide onboarding-guide" id="guide-content" tabindex="-1">'
            '<nav class="guide-actions" aria-label="指南操作"><a href="/#settings">返回接入与设置</a>'
            '<a href="/static/muse-onboarding.md" download="MUSE-ONBOARDING-README.md">下载 Markdown</a>'
            '<a href="/static/integration.html">详细接口协议</a></nav>'
            + blocks[0] + '<details class="guide-toc"><summary>目录</summary><nav aria-label="指南目录">'
            + ''.join(toc) + '</nav></details>' + '\n'.join(blocks[1:])
            + f'</main><!-- source-sha256:{digest} --></body></html>\n')


def build(root=ROOT, check=False):
    raw = (root / SOURCE).read_bytes()
    expected = {PUBLIC: raw, PAGE: render(raw.decode()).encode()}
    for path, content in expected.items():
        target = root / path
        if check:
            if not target.is_file() or target.read_bytes() != content:
                raise ValueError(f'{path} 与接入正文不同步，请运行 python3 scripts/build_docs.py')
        else:
            target.write_bytes(content)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        build(check=args.check)
        print('接入指南：' + ('同源检查通过' if args.check else '已生成网页与 Markdown'))
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
