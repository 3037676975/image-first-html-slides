"""Regression tests for image-first release checks. Set PLAYER_HTML for real imports."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from deliver import deliver, lock
from player_review import preflight, check_detail


class PlayerReview(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root/'inventory').mkdir()
        refs = [self.root/'A.png', self.root/'B.png']
        for ref, color in zip(refs, ['white','ivory']):
            Image.new('RGB', (640,360), color).save(ref)
        self.plan = lock(self.root, 'Demo', 2, refs)
        self.sizes = [(640,360)]*2
        self.slides = [dict(src=''), dict(src='')]
        for page in self.plan['pages']:
            key = page['id']
            self.write(key)
            item = dict(id='title', kind='heading', required=True,
                        representation='native-text', bbox=[0,0,300,120])
            data = dict(reference_size=[640,360], regions=[dict(items=[item])])
            (self.root/'inventory'/f'{key}.json').write_text(json.dumps(data),encoding='utf8')

    def write(self, key, style='color:#152f3c'):
        (self.root/'pages'/f'{key}.html').write_text(
            f'<!doctype html><meta name="slide-id" content="{key}">'
            f'<h1 id="title" style="{style}">Slide {key}</h1>',encoding='utf8')

    def test_inventory_required_per_page(self):
        preflight(self.root,self.plan,self.sizes,self.slides)
        (self.root/'inventory'/'02.json').unlink()
        with self.assertRaisesRegex(FileNotFoundError,'02.json'):
            preflight(self.root,self.plan,self.sizes,self.slides)

    def test_bitmap_without_manifest(self):
        path = self.root/'inventory'/'01.json'
        path.write_text(path.read_text().replace('native-text','green-source-image'))
        with self.assertRaisesRegex(FileNotFoundError, 'asset_manifest'):
            preflight(self.root,self.plan,self.sizes,self.slides)

    def test_undeclared_bitmaps(self):
        with self.assertRaisesRegex(ValueError,'位图'):
            self.slides[1]['src'] = '<img src="data:image/png;base64,AAAA">'
            preflight(self.root,self.plan,self.sizes,self.slides)

    def test_small_photo_and_fake_upscale(self):
        item = dict(id='sample',kind='photo',bbox=[20,30,100,90])
        screen = (960,540)
        check_detail(item,screen,(160,120),(160,120))
        for dims in [((80,60),(160,120)), ((200,200),(158,120))]:
            with self.assertRaisesRegex(ValueError, '分辨率不足'):
                check_detail(item,screen,*dims)

    @unittest.skipUnless(os.getenv('PLAYER_HTML'), 'set PLAYER_HTML to dist/Player.html')
    def test_no_gradient_blocks(self):
        self.write('01','background:linear-gradient(125deg,#cdb48f,#fff8e8);'
                        'background-clip:text;color:transparent')
        with self.assertRaisesRegex(ValueError,'色块'):
            deliver(self.root,Path(os.environ['PLAYER_HTML']))
        self.assertFalse((self.root/'delivery').exists())

    @unittest.skipUnless(os.getenv('PLAYER_HTML'), 'set PLAYER_HTML to dist/Player.html')
    def test_real_player_screenshots(self):
        deliver(self.root,Path(os.environ['PLAYER_HTML']))
        review, = (self.root/'review').iterdir()
        output = self.root/'delivery'
        self.assertEqual(sorted(f.suffix for f in output.iterdir()),['.html','.png'])
        with Image.open(next(output.glob('*.png'))) as board:
            for i, key in enumerate(['01','02']):
                folder = review/key
                self.assertTrue((folder/'preview.png').is_file())
                self.assertTrue((folder/'comparison.json').is_file())
                with Image.open(folder/'player.png') as frame:
                    self.assertEqual(frame.size,(1920,1080))
                    y = 64 + 1176*i
                    crop = board.crop((1984,y,3904,y+1080))
                    self.assertIsNone(ImageChops.difference(frame.convert('RGB'),crop).getbbox())
