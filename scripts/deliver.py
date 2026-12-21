"""Build one offline presentation and one comparison PNG from a confirmed plan."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import sys
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps, ImageFont, ImageChops, ImageStat
from offline import Bundle, LIMIT
from verify_render import load_rgb
import player_review

HERE = Path(__file__).resolve().parent
FORMAT = {'format':'open-html-presentation','formatVersion':'1.0.0'}
SAFE = re.compile(r'^[^<>:"/\\|?*\x00-\x1f]{1,72}$')


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',',':')).replace('<', r'\u003c')


def lock(folder, title, expected, sources):
    """Record only images the client selected, in the order they approved."""
    if not 1 <= expected <= 200 or len(sources) != expected:
        raise ValueError(f'确认 {expected} 页，收到 {len(sources)} 张原稿。请核对，不能自动补页或删页。')
    if not SAFE.fullmatch(title) or title.strip(' .') != title:
        raise ValueError('请用简短的演示名，不含路径或特殊符号')
    folder = folder.resolve()
    pages = []
    for n, source in enumerate(sources,1):
        ref = source.resolve(strict=True)
        if not ref.is_relative_to(folder):
            raise ValueError('请将原稿放在项目目录内')
        with Image.open(ref) as image:
            image.verify()
        pages.append(dict(id=f'{n:02d}', name=ref.stem, reference=ref.relative_to(folder).as_posix(),
                          sha256=digest(ref.read_bytes())))
    plan = dict(title=title, count=expected, pages=pages)
    with (folder/'plan.json').open('x', encoding='utf-8') as out:
        json.dump(plan,out,ensure_ascii=False,indent=2)
    (folder/'pages').mkdir(exist_ok=True)
    return plan


def validate_plan(root):
    plan = json.loads((root/'plan.json').read_text(encoding='utf-8-sig'))
    count, pages, title = plan['count'], plan['pages'], plan['title']
    if type(count) is not int or not 1<=count<=200 or not isinstance(pages,list) or len(pages)!=count:
        raise ValueError('确认页数必须是 1 至 200，并与清单一致')
    if not SAFE.fullmatch(title) or title.strip(' .') != title:
        raise ValueError('演示名称无效')
    expected = [f'{i:02d}' for i in range(1,count+1)]
    if [p['id'] for p in pages] != expected:
        raise ValueError('清单页号缺失、重复或乱序，必须从 01 连续编号')
    names = {i+'.html' for i in expected}
    actual = {p.relative_to(root/'pages').as_posix() for p in (root/'pages').rglob('*')
              if p.is_file() and p.suffix.lower() in ('.html','.htm')}
    if actual != names:
        missing, extra = sorted(names-actual), sorted(actual-names)
        raise ValueError('页面与清单不符。缺少 '+('、'.join(missing) or '无')+'，多出 '+('、'.join(extra) or '无'))
    refs, seen = [], {}
    for p in pages:
        if not isinstance(p['name'],str) or not p['name'].strip():
            raise ValueError(f"{p['id']} 缺少标题")
        ref = (root/p['reference']).resolve(strict=True)
        if not ref.is_relative_to(root) or digest(ref.read_bytes()) != p['sha256']:
            raise ValueError(f"{p['id']} 原稿已被替换，请重新确认")
        first = seen.setdefault(p['sha256'], p['id'])
        if first != p['id'] and p.get('repeatOf') != first:
            raise ValueError(f"{p['id']} 与 {first} 的原稿相同，请确认是否确需重复")
        if 'repeatOf' in p and (first == p['id'] or p['repeatOf'] != first):
            raise ValueError('重复授权必须指向相同原稿首次出现的页号')
        refs.append(ref)
    return plan, refs


def assemble(root):
    plan, refs = validate_plan(root)
    pages, sizes, seen = [], [], {}
    total = 0
    for item, ref in zip(plan['pages'],refs):
        key = item['id']
        path = (root/'pages'/(key+'.html')).resolve(strict=True)
        if not path.is_relative_to(root) or path.stat().st_size>LIMIT:
            raise ValueError(f'{key} 源文件路径或大小不正确')
        try:
            src = Bundle(path.read_text(encoding='utf-8-sig'), path.parent,root,key,set(refs)).result()
        except ValueError as error:
            raise ValueError(f'第 {key} 页，{error}') from error
        clean = re.sub(r'<!--.*?-->|<meta\b[^>]*>|<title\b.*?</title>', '', src, flags=re.S|re.I)
        fingerprint = digest(clean.strip().encode())
        first = seen.setdefault(fingerprint,key)
        if first!=key and first!=item.get('repeatOf'):
            raise ValueError(f'{key} 与 {first} 页面内容重复')
        with Image.open(ref) as im:
            size = ImageOps.exif_transpose(im).size
        w,h = size
        if max(w,h)>8192 or w*h>20_000_000:
            raise ValueError('请把单页原稿调整到 8192 像素以内，最多 2000 万像素')
        sizes.append(size)
        total += len(src.encode())
        if total>LIMIT:
            raise ValueError('素材总量超过 100 MB，请压缩后重试')
        pages.append(dict(kind='html',name=item['name'],ratio=w/h,src=src,slideId=key))
    common = dict(**FORMAT,title=plan['title'])
    deck = dict(**common,pages=pages)
    manifest = dict(**common,creator='AI 演示实验室',entry='self-contained-html',deckId='deck',
                    packaging=dict(singleFile=True,assetsEmbedded=True,externalRuntimeDependencies=[]),
                    player=dict(embedded=True),content=dict(pages=plan['count'],supportsOffline=True,
                    interactive=any(re.search(r'(?i)<button\b|data-hotspot|onclick\s*=|<a\s',p['src']) for p in pages)))
    values = dict(TITLE=html.escape(plan['title']),META=encode(manifest),DECK=encode(deck))
    template = (HERE/'viewer.html').read_text(encoding='utf8')
    output = re.sub(r'__(TITLE|META|DECK)__',lambda m:values[m[1]],template)
    if len(output.encode('utf8'))>LIMIT:
        raise ValueError('演示文件超过 100 MB，请压缩素材后再交付')
    return output, plan, refs, sizes


def check_output(source,plan):
    def read(key):
        pattern = r'<script id="'+key+r'" type="application/json">(.*?)</script>'
        found = re.findall(pattern,source,flags=re.S)
        if len(found)!=1:
            raise ValueError('缺少或重复的播放数据 '+key)
        return json.loads(found[0])
    manifest, deck = read('html-presentation-manifest'),read('deck')
    for data in [manifest,deck]:
        if any(data.get(k)!=v for k,v in FORMAT.items()) or data['title']!=plan['title']:
            raise ValueError('文件版本或标题不一致')
    if len(deck['pages'])!=plan['count'] or manifest['content']['pages']!=plan['count']:
        raise ValueError('导出后页数与清单不符')
    for p,entry in zip(deck['pages'],plan['pages']):
        if (p['kind']!='html' or not p['src'] or not p['ratio']>0 or
            p['slideId']!=entry['id'] or p['name']!=entry['name']):
            raise ValueError('导出后页号、顺序或页面数据异常')
    return deck


def check_match(actual, originals, current):
    """Flag a strong cross-match. Small differences still need human review."""
    small = actual.resize((48,27),Image.Resampling.LANCZOS)
    def distance(ref):
        return sum(ImageStat.Stat(ImageChops.difference(small,ref)).mean)/3
    own = distance(originals[current])
    if own > 18:
        for pos,other in enumerate(originals):
            if pos!=current and distance(other)<min(7,own*.23):
                raise ValueError(f'第 {current+1} 页与第 {pos+1} 张原稿更接近，请核对页面顺序')


def capture(file, sizes, plan, refs, output, *, player=None, review=None, root=None):
    """Exercise the generated viewer, never the input HTML or a mock render."""
    from playwright.sync_api import sync_playwright, Error
    width = min(1280, max(w for w,h in sizes))
    width = max(80,min(width, int(36000/sum(max(.6,h/w) for w,h in sizes))))
    heights = [max(1,round(width*h/w)) for w,h in sizes]
    if not player and (sum(heights)>54000 or max(heights)>10000):
        raise ValueError('页面过长，无法安全排入单张对比图')
    margin, gap, label = 18, 16, 36
    if not player:
        board = Image.new('RGB',(2*width+2*margin+gap,sum(heights)+len(sizes)*(label+margin)), '#edf4f6')
        draw = ImageDraw.Draw(board)
        font = ImageFont.load_default(size=min(17,max(10,width//12)))
    originals = [load_rgb(path).resize((48,27),Image.Resampling.LANCZOS) for path in refs]
    hashes = {}
    y = 0
    with sync_playwright() as api:
        exe = os.getenv('CHROMIUM') or (None if Path(api.chromium.executable_path).exists()
                                       else shutil.which('chromium') or shutil.which('google-chrome'))
        try:
            browser = api.chromium.launch(executable_path=exe)
        except Error as exc:
            raise ValueError('无法启动 Chromium，请运行 python -m playwright install chromium 或设置 CHROMIUM') from exc
        try:
            context = browser.new_context(offline=True, reduced_motion='reduce',accept_downloads=False)
            tab = context.new_page()
            tab.set_default_timeout(18000)
            errors = []
            tab.on('pageerror',lambda error: errors.append(str(error)[:120]))
            tab.on('requestfailed',lambda req: errors.append('资源加载失败 '+req.url[:80]))
            tab.on('console',lambda msg: errors.append(msg.text[:140]) if msg.type=='error' else None)
            tab.goto(file.as_uri())
            if tab.locator('#deck').count()!=1:
                raise ValueError('无法读取播放文件')
            for i,(entry,ref,size,height) in enumerate(zip(plan['pages'],refs,sizes,heights)):
                num = entry['id']
                tab.set_viewport_size(dict(zip(('width','height'),size)))
                if i:
                    tab.locator('button[aria-label="下一页"]').evaluate('b=>b.click()')
                frame = tab.frame_locator('iframe')
                frame.locator(f'meta[name="slide-id"][content="{num}"]').wait_for(state='attached')
                frame.locator('body').evaluate('''async body=>{
                  const d=body.ownerDocument;
                  await Promise.all(Array.from(d.images, img=>{
                    if (!img.getAttribute('src')) return;
                    img.loading='eager';return img.decode()
                  }));
                  await d.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                }''')
                tab.locator('nav').evaluate("el=>el.style.display='none'")
                data = tab.screenshot(animations='disabled',caret='hide')
                actual = Image.open(BytesIO(data)).convert('RGB')
                if actual.size != size or tab.locator('output').text_content()!=f"{i+1} / {len(sizes)}":
                    raise ValueError(f'第 {num} 页画布尺寸或页码有误 {actual.size}，预期 {size}')
                if errors:
                    raise ValueError(f'第 {num} 页加载异常，{errors[0]}')
                if all(a==b for a,b in actual.getextrema()):
                    raise ValueError(f'第 {num} 页只有纯色，请检查内容')
                check_match(actual,originals,i)
                first = hashes.setdefault(digest(actual.tobytes()),num)
                if num!=first and entry.get('repeatOf')!=first:
                    raise ValueError(f'第 {num} 页与第 {first} 页渲染结果完全相同')
                if player:
                    player_review.compare_native(root,review,entry,ref,actual)
                    continue
                for col,(caption,picture) in enumerate([('ORIGINAL',load_rgb(ref)),('HTML',actual)]):
                    x = margin+col*(width+gap)
                    draw.text((x,y+9),num+'   '+caption,fill='#095f5d',font=font)
                    board.paste(picture.resize((width,height),Image.Resampling.LANCZOS),(x,y+label))
                y += height+label+margin
                print(f"[{num}/{len(sizes)}] {entry['name']}")
            if player:
                context.close()
                player_review.run_player(browser,player,file,plan,review)
        except Error as error:
            raise ValueError('离线检查失败，请检查脚本、图片及 Chromium 安装。'+str(error)[:180]) from error
        finally:
            browser.close()
    if player:
        player_review.board(plan,refs,review,output)
    else:
        board.save(output)


def deliver(root, player=None):
    output, plan, refs, sizes = assemble(root)
    dest = root/('delivery' if player else 'review/draft')
    if dest.is_symlink() or (dest.exists() and any(dest.iterdir())):
        raise ValueError(f'请先将上一版 {dest.name} 目录改名留存，再重新生成')
    if (root/'review').is_symlink():
        raise ValueError('review 不能是软链接')
    (root/'review').mkdir(exist_ok=True)
    review = None
    if player:
        if not player.is_file():
            raise ValueError('请指定已构建的官方 dist/Player.html')
        review = Path(tempfile.mkdtemp(prefix='run-',dir=root/'review'))
        print('本次核验目录',review)
    with tempfile.TemporaryDirectory(dir=root) as directory:
        temp = Path(directory)
        play = temp/(plan['title']+'_演示.html')
        play.write_bytes(output.encode('utf8'))
        deck = check_output(play.read_text(encoding='utf8'),plan)
        if player:
            player_review.preflight(root,plan,sizes,deck['pages'])
        del deck
        capture(play,sizes,plan,refs,temp/(plan['title']+'_复刻对比.png'),
                player=player,review=review,root=root)
        if dest.exists():
            dest.rmdir()
        temp.rename(dest)
    if player:
        print(f"共 {plan['count']} 页通过自动检查。交付前须按 AI.md 逐页目视复核。候选文件位于 {dest}")
    else:
        print(f"仅完成内置放映器预检，未验证播放器导入。正式交付请使用 build --player。草稿位于 {dest}")


def main():
    parser = argparse.ArgumentParser(description='按已确认的原稿顺序打包离线演示')
    subs = parser.add_subparsers(dest='command',required=True)
    start = subs.add_parser('plan',help='客户确认页数及顺序后锁定清单')
    start.add_argument('--title',required=True)
    start.add_argument('--count',required=True,type=int)
    start.add_argument('--confirmed',action='store_true',required=True)
    start.add_argument('refs',type=Path,nargs='+')
    build = subs.add_parser('build',help='打包并逐页断网核验')
    build.add_argument('--player',type=Path,help='正式核验时指定官方 dist/Player.html，省略仅作草稿预检')
    args = parser.parse_args()
    root = Path.cwd().resolve()
    try:
        if args.command=='plan':
            plan = lock(root,args.title,args.count,args.refs)
            for p in plan['pages']:
                print(p['id'],p['reference'],'-> pages/'+p['id']+'.html')
        else:
            deliver(root,player=args.player)
    except (KeyError,TypeError,ValueError,OSError,ImportError) as error:
        sys.exit(f'未交付。{error}')


if __name__=='__main__':
    main()
