"""Offline review of a packaged deck in AI 演示实验室, on top of the standalone check."""
import base64
import json
import re
from argparse import Namespace
from hashlib import sha256
from io import BytesIO
from math import ceil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from verify_render import load_rgb, verify

SCREEN = (1920, 1080)
ACTIVE = '#stage .slide-layer:not([inert]):not(.pending) iframe'
BITMAPS = {'green-source-image', 'complete-card-image'}


def read_assets(root):
    rows = json.loads((root/'asset_manifest.json').read_text(encoding='utf8'))
    records = {row['file']: row for row in rows}
    if not records or len(records) != len(rows):
        raise ValueError('提取清单为空或存在重名素材')
    with Image.open(root/'asset_preview.png') as preview:
        preview.verify()
    checked = set()
    for file, row in records.items():
        if Path(file).name != file or Path(row['source']).name != row['source']:
            raise ValueError('素材清单必须使用文件名')
        for image, field in [(root/'assets'/file, 'output_size'), (root/row['source'], 'source_size')]:
            if image in checked:
                continue
            with Image.open(image) as img:
                if list(img.size) != row[field]:
                    raise ValueError(f'素材尺寸与提取记录不符 {image.name}')
                img.verify()
            checked.add(image)
    return records


def check_detail(item, size, extracted, embedded):
    """The visible reference box is a minimum. Crops and interactive zoom still need review."""
    if item['kind'] not in {'icon', 'photo', 'logo', 'detail'}:
        return
    scale = min(SCREEN[0]/size[0], SCREEN[1]/size[1])
    x, y, right, bottom = item['bbox']
    w, h = ceil((right-x)*scale), ceil((bottom-y)*scale)
    if min(extracted[0],embedded[0]) < w or min(extracted[1],embedded[1]) < h:
        raise ValueError(f"{item['id']} 分辨率不足，1080p 放映至少需要 {w} × {h}，请重新生成高清素材")


def preflight(root, plan, sizes, slides):
    """Require the actual per-page inventories and green-source outputs, before launch."""
    records = None
    for page, size, slide in zip(plan['pages'], sizes, slides, strict=True):
        key = page['id']
        path = root / 'inventory' / (key + '.json')
        data = json.loads(path.read_text(encoding='utf8'))
        items = [item for group in data['regions'] for item in group['items']]
        ids = {item['id'] for item in items}
        if data['reference_size'] != list(size) or not items or len(ids) != len(items):
            raise ValueError(f'{key} 清单尺寸、项目数量或 ID 异常')
        images = set(re.findall(r'data:image/(?:png|jpeg|webp|avif|gif);base64,([a-zA-Z0-9+/=]+)',
                                slide['src'], re.I))
        mapped = {}
        for item in items:
            name = item['id']
            if (not name or not item.get('kind') or not item.get('bbox')
                    or type(item.get('required')) is not bool
                    or item.get('representation') not in BITMAPS | {'layout-html','native-text','optional-inline-svg'}):
                raise ValueError(f'{key} 清单项目 {name} 缺少类型、坐标、必选标记或表示方式')
            parent = item.get('included_in')
            if parent:
                if parent not in ids or parent == name:
                    raise ValueError(f'{key} 清单项目 {name} 的父项无效')
                continue
            if item['representation'] not in BITMAPS or (not item['required'] and not item.get('asset')):
                continue
            if records is None:
                records = read_assets(root)
            asset = item.get('asset')
            if asset not in records:
                raise ValueError(f'{key} 清单项目 {name} 缺少与提取清单对应的 asset 文件名')
            file = (root/item.get('embedded', 'assets/'+asset)).resolve(strict=True)
            if not file.is_relative_to(root):
                raise ValueError(f'{key} 素材必须在工作目录内')
            if file not in mapped:
                with Image.open(file) as img:
                    dimensions = img.size
                mapped[file] = (base64.b64encode(file.read_bytes()).decode('ascii'), dimensions)
            encoded, dimensions = mapped[file]
            if encoded not in images:
                raise ValueError(f'{key} 清单素材 {name} 未按记录嵌入该页，请核对文件和 embedded 路径')
            check_detail(item, size, records[asset]['output_size'], dimensions)
        if images - {value for value, _ in mapped.values()}:
            raise ValueError(f'{key} 页含未列入本页清单的位图，请核对提取记录')


def compare_native(root, review, entry, ref, screen):
    folder = review / entry['id']
    folder.mkdir()
    render = folder / 'standalone.png'
    screen.save(render)
    verify(Namespace(reference=ref, html=None, render=render, out_dir=folder,
                     inventory=root/'inventory'/(entry['id']+'.json'), threshold=12,
                     max_diff_ratio=None))


def ready(frame, key):
    frame.locator(f'meta[name="slide-id"][content="{key}"]').wait_for(state='attached')
    issues = frame.locator('body').evaluate("""async () => {
      await Promise.all([...document.images].map(img => {
        img.loading='eager'; return img.decode();
      }));
      await document.fonts.ready;
      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      const errors=[...document.fonts].filter(f=>f.status==='error').map(f=>f.family);
      for(const el of document.body.querySelectorAll('*')){
        if (!el.childNodes.length) continue;
        const style=getComputedStyle(el);
        if (style.backgroundClip.split(',').some(x=>x.trim()==='text') &&
            style.backgroundImage!=='none' && el.textContent.trim()){
          errors.push('文字背景裁切可能显示为色块 '+(el.id||el.textContent.trim().slice(0,20)));
          break;
        }
      }
      return errors;
    }""")
    if issues:
        raise ValueError(f'{key} 字体或文字样式风险 {issues}')


def run_player(browser, player, file, plan, review):
    """Read only the newly packaged file through the player's own file input."""
    tab = browser.new_page(offline=True, viewport={'width':1366, 'height':850},
                           device_scale_factor=1, reduced_motion='reduce')
    tab.set_default_timeout(22000)
    errors = []
    tab.on('pageerror', lambda e: errors.append(str(e)[:120]))
    tab.on('requestfailed', lambda r: errors.append(r.url[:80]))
    tab.on('console', lambda m: errors.append(m.text[:120]) if m.type == 'error' else None)
    tab.goto(player.resolve(strict=True).as_uri())
    tab.locator('#welcome').wait_for(state='detached')
    tab.locator('#picker').set_input_files(file)
    n = plan['count']
    tab.wait_for_function('msg=>document.querySelector("#toast").textContent===msg',
                          arg=f'已导入 {n} 页')
    thumbs = tab.locator('#thumbs .thumb')
    if thumbs.locator('strong').all_text_contents() != [p['name'] for p in plan['pages']]:
        raise ValueError('导入后的缩略图数量、顺序或标题与清单不一致')
    for i, page in enumerate(plan['pages']):
        key = page['id']
        thumb = thumbs.nth(i)
        thumb.click()
        ready(thumb.frame_locator('iframe'), key)
        ready(tab.frame_locator(ACTIVE), key)
        tab.screenshot(path=review/key/'preview.png', animations='disabled')
    thumbs.first.click()
    ready(tab.frame_locator(ACTIVE), plan['pages'][0]['id'])
    tab.set_viewport_size(dict(zip(('width','height'),SCREEN)))
    tab.locator('#play').click()
    tab.wait_for_function("document.body.classList.contains('showing') && !!document.fullscreenElement")
    seen = {}
    for i, page in enumerate(plan['pages']):
        key = page['id']
        if i:
            tab.keyboard.press('PageDown')
        ready(tab.frame_locator(ACTIVE), key)
        if tab.locator('#pos').text_content().strip() != f'{i+1} / {n}':
            raise ValueError(f'{key} 实播页码不正确')
        shot = tab.screenshot(animations='disabled', caret='hide')
        pic = Image.open(BytesIO(shot)).convert('RGB')
        if pic.size != SCREEN or all(a==b for a,b in pic.getextrema()):
            raise ValueError(f'{key} 放映画面尺寸有误或空白')
        first = seen.setdefault(sha256(pic.tobytes()).digest(), key)
        if key != first and first != page.get('repeatOf'):
            raise ValueError(f'{key} 与 {first} 的放映画面完全相同')
        (review/key/'player.png').write_bytes(shot)
    if n>1:
        tab.keyboard.press('PageUp')
        ready(tab.frame_locator(ACTIVE), plan['pages'][-2]['id'])
    if errors:
        raise ValueError('播放器加载失败 '+errors[0])
    tab.close()


def board(plan, refs, review, output):
    """Keep the full-resolution captures even for very long decks."""
    n = len(refs)
    w, h = SCREEN
    while (2*w+96)*(h+96)*n > 70_000_000 or (h+96)*n > 54000:
        w, h = w*3//4, h*3//4
    bg = '#102e3b'
    sheet = Image.new('RGB',(w*2+96,(h+96)*n),bg)
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=min(28,w//17))
    for i,(p,ref) in enumerate(zip(plan['pages'],refs)):
        key = p['id']
        y = i*(h+96)
        right = load_rgb(review/key/'player.png')
        left = ImageOps.pad(load_rgb(ref),(w,h),method=Image.Resampling.LANCZOS,color=bg)
        if (w,h) != SCREEN:
            right = right.resize((w,h), Image.Resampling.LANCZOS)
        for x, label, img in [(32,'ORIGINAL',left),(64+w,'PLAYER 1080p',right)]:
            draw.text((x,y+22), f'{key}   /   {label}', fill='#f9ebd0', font=font)
            sheet.paste(img,(x,y+64))
    sheet.save(output)
    print(f'对比图每格 {w} × {h}，完整实播图保留在 {review}')
