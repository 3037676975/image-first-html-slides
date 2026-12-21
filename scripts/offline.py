"""Bundle trusted local slide sources. Leave unrelated inline code and SVG intact."""
from __future__ import annotations

import base64
import html
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

TYPES = {'png':'image/png', 'jpg':'image/jpeg', 'jpeg':'image/jpeg', 'webp':'image/webp',
         'gif':'image/gif', 'svg':'image/svg+xml', 'avif':'image/avif', 'woff':'font/woff',
         'woff2':'font/woff2', 'ttf':'font/ttf', 'otf':'font/otf', 'mp3':'audio/mpeg',
         'mp4':'video/mp4', 'ogg':'audio/ogg', 'webm':'video/webm', 'wav':'audio/wav',
         'vtt':'text/vtt'}
URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^()]*?))\s*\)""", re.I)
LIMIT = 100_000_000


def local(base: Path, location: str, root: Path) -> Path:
    u = urlsplit(location.strip())
    target = (base / unquote(u.path)).resolve()
    if u.scheme or u.netloc or not target.is_relative_to(root) or not target.is_file():
        raise ValueError(f'资源必须在项目内且可读取，请检查 {location[:130]}')
    if target.stat().st_size > LIMIT:
        raise ValueError(f'资源过大，请先压缩 {target.name}')
    return target


class Bundle(HTMLParser):
    def __init__(self, source, folder, root, page_id, reference_files):
        super().__init__(convert_charrefs=False)
        self.folder, self.root = folder, root
        self.refs = reference_files
        self.edits, self.ids = [], []
        self.offsets = [0] + [m.end() for m in re.finditer('\n', source)]
        self.source = source
        self.in_style = False
        self.feed(source)
        self.close()
        if self.ids != [page_id]:
            raise ValueError(f'页号与清单不符。页面应有且仅有 <meta name="slide-id" content="{page_id}">')

    def position(self):
        line, col = self.getpos()
        return self.offsets[line-1] + col

    def put(self, length, value):
        start = self.position()
        self.edits.append((start, start+length, value))

    def result(self):
        start = 0
        chunks = []
        for first, last, value in self.edits:
            chunks.extend((self.source[start:first], value))
            start = last
        chunks.append(self.source[start:])
        return ''.join(chunks)

    def resource(self, value, base):
        if value.lower().startswith('data:') or value.startswith('#'):
            return value
        path = local(base, value, self.root)
        mime = TYPES.get(path.suffix.lower()[1:])
        if not mime or path in self.refs:
            raise ValueError(f'不能把原稿或不支持的文件打包为素材 {path.name}')
        encoded = base64.b64encode(path.read_bytes()).decode('ascii')
        fragment = urlsplit(value).fragment
        return f'data:{mime};base64,{encoded}' + ('#'+fragment if fragment else '')

    def css(self, text, base):
        if re.search(r'@import\b|image-set\s*\(', text, re.I):
            raise ValueError('请展开 CSS @import / image-set，改用普通 url()')
        def replace(match):
            source = next(group for group in match.groups() if group is not None)
            if source.startswith(('#','data:')):
                return match[0]
            return 'url("' + self.resource(source, base) + '")'
        return URL.sub(replace, text)

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text()
        values = dict(attrs)
        if len(attrs) != len(values):
            raise ValueError(f'{tag} 存在重复属性')
        if tag == 'meta' and values.get('name') == 'slide-id':
            self.ids.append(values.get('content'))
        if tag == 'meta' and (values.get('http-equiv') or '').lower() == 'refresh':
            raise ValueError('页面不能自动跳转')
        if tag in {'iframe','frame','embed','object','base'} or 'srcset' in values:
            raise ValueError(f'请先展开嵌套资源或 srcset（{tag}）')
        if tag == 'style':
            self.in_style = True
        if tag == 'link' and 'href' in values:
            if (values.get('rel') or '').lower() != 'stylesheet':
                raise ValueError('仅支持本地样式表，请移除其他 link 引用')
            file = local(self.folder, values['href'], self.root)
            if file.suffix.lower() != '.css':
                raise ValueError('请引用 .css 样式表')
            styles = self.css(file.read_text(encoding='utf-8-sig'), file.parent)
            if '</style' in styles.lower():
                raise ValueError('外部样式表含结束标签')
            media = html.escape(values.get('media') or 'all', quote=True)
            self.put(len(raw), f'<style media="{media}">{styles}</style>')
            return
        if tag == 'script':
            if values.get('id') == 'deck':
                raise ValueError('请提供单页 HTML，不能在一页内嵌套整份演示')
            if (values.get('type') or '').lower() == 'module':
                raise ValueError('请先把模块打包为普通脚本')
            if 'src' in values:
                if 'defer' in values or 'async' in values:
                    raise ValueError('请将外部脚本移到 body 末尾并移除 defer / async')
                file = local(self.folder, values['src'], self.root)
                if file.suffix.lower() != '.js':
                    raise ValueError('仅支持本地 .js 脚本')
                script = file.read_text(encoding='utf-8-sig')
                if '</script' in script.lower():
                    raise ValueError('外部脚本需转义 script 结束标签')
                self.put(len(raw), '<script>' + script)
                return
        change = False
        for name, value in attrs:
            if not value:
                continue
            if name in ('src','poster','background','xlink:href') or (name == 'href' and tag != 'a'):
                values[name] = self.resource(value, self.folder)
            if name == 'style':
                values[name] = self.css(value, self.folder)
            if name == 'href' and tag == 'a' and not value.startswith('#'):
                raise ValueError('离线演示请把外链替换为页内按钮')
            change |= value != values[name]
        if change:
            args = ''.join(' '+k+('' if v is None else '="'+html.escape(v, quote=True)+'"')
                           for k,v in values.items())
            self.put(len(raw), '<'+tag+args+('/>' if raw.endswith('/>') else '>'))

    def handle_endtag(self, tag):
        if tag == 'style':
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.put(len(data), self.css(data, self.folder))
