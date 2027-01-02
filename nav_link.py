#!/usr/bin/env python3
"""Add or remove the "推送设置" link in the Pi-Star dashboard menu.

Usage: nav_link.py inject|remove index.php [...]
"""
import io
import re
import sys

LINK = '<a href="/admin/push_admin.php" style="color: #ffffff;">\u63a8\u9001\u8bbe\u7f6e</a> | '
ANCHOR = re.compile(r'<a\s+href=["\']/admin/(?:update|power|configure)\.php["\']')


def in_php_comment(text, pos):
    """Whether pos is inside a //, # or /* */ comment (not string-aware)."""
    state, i, size = 0, 0, len(text)
    while i < pos:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < size else ''
        if state == 0:
            if ch == '/' and nxt == '*':
                state, i = 2, i + 1
            elif ch == '/' and nxt == '/':
                state, i = 1, i + 1
            elif ch == '#':
                state = 1
        elif state == 1:
            if ch == '\n':
                state = 0
        elif state == 2:
            if ch == '*' and nxt == '/':
                state, i = 0, i + 1
        i += 1
    return state != 0


def strip(src):
    # Drop our own `echo` lines and inline links | 去掉我们注入的内容
    src = ''.join(line for line in src.splitlines(True)
                  if not (line.lstrip().startswith('echo ') and 'push_admin.php' in line))
    return src.replace(LINK, '')


def inject(path):
    try:
        src = io.open(path, encoding='utf-8', errors='ignore').read()
    except OSError:
        return
    original = src
    src = strip(src)
    pos = next((m.start() for m in ANCHOR.finditer(src)
                if not in_php_comment(src, m.start())), None)
    if pos is None:
        return
    line_start = src.rfind('\n', 0, pos) + 1
    line_end = src.find('\n', pos)
    anchor_line = src[line_start: line_end if line_end >= 0 else len(src)]
    if re.match(r'\s*(echo|print)\b', anchor_line):
        # The anchor sits inside a PHP echo/print statement. A whole new echo
        # must go at the START of that line as its own statement. Splicing it
        # at `pos` lands inside the existing string literal, which is a parse
        # error and turns the entire dashboard into HTTP 500.
        indent = re.match(r'\s*', anchor_line).group(0)
        insert = indent + 'echo \' <a href="/admin/push_admin.php" style="color: #ffffff;">\u63a8\u9001\u8bbe\u7f6e</a> |\'."\\n";\n'
        src = src[:line_start] + insert + src[line_start:]
    else:
        src = src[:pos] + LINK + src[pos:]
    if src == original:
        return
    try:
        io.open(path, 'w', encoding='utf-8').write(src)
        print('  (导航链接已注入 %s)' % path)
    except OSError as exc:
        print('  (写入失败 %s: %s)' % (path, exc))


def remove(path):
    try:
        with io.open(path, encoding='utf-8', errors='ignore') as fh:
            src = fh.read()
        cleaned = strip(src)
        if cleaned != src:
            with io.open(path, 'w', encoding='utf-8') as fh:
                fh.write(cleaned)
    except OSError as exc:
        print('  (写入失败 %s: %s)' % (path, exc))


def main(argv):
    actions = {'inject': inject, 'remove': remove}
    if not argv or argv[0] not in actions:
        sys.exit('usage: nav_link.py inject|remove FILE...')
    for path in argv[1:]:
        actions[argv[0]](path)


if __name__ == '__main__':
    main(sys.argv[1:])
