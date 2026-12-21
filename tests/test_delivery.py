import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from deliver import assemble, check_output, deliver, lock, check_match


class Delivery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.refs = [self.root/f'{n}.png' for n in (1,2)]
        for color,ref in zip(('red','navy'),self.refs):
            Image.new('RGB',(640,360),color).save(ref)
        self.plan = lock(self.root,'青铜与文明',2,self.refs)
        self.folder = self.root/'pages'
        self.a,self.b = [self.folder/f'{n}.html' for n in ('01','02')]
        self.write(self.a,'01','One')
        self.write(self.b,'02','Two')
        (self.folder/'common.css').write_text("body {background:url('star.svg');color:navy}",encoding='utf8')
        (self.folder/'star.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="25" height="30"><circle r="10" fill="green"/></svg>')
        (self.folder/'show.js').write_text("document.querySelector('button').onclick=e=>e.target.textContent='ok';")

    def write(self,file,key,name):
        file.write_text(f'''<!DOCTYPE html><html><head><meta name="slide-id" content="{key}">
        <link href="common.css" rel="stylesheet"></head><body><h1>{name}</h1>
        <img src="star.svg"><button>view</button><script src="show.js"></script></body></html>''',encoding='utf8')

    def reject(self,reason):
        with self.assertRaisesRegex(ValueError,reason): assemble(self.root)
        self.assertFalse((self.root/'delivery').exists())
        self.assertFalse((self.root/'review'/'draft').exists())

    def test_wrong_input_count(self):
        with self.assertRaisesRegex(ValueError,'确认 3 页'): lock(self.root,'test',3,self.refs)

    def test_source_changed(self):
        self.refs[1].write_bytes(self.refs[0].read_bytes())
        self.reject('原稿已被替换')

    def test_missing(self):
        self.b.unlink()
        self.reject('缺少 02')

    def test_extra(self):
        self.write(self.folder/'03.html','03','Three')
        self.reject('多出 03')

    def test_swapped(self):
        self.write(self.a,'02','Two')
        self.write(self.b,'01','One')
        self.reject('页号')

    def test_wrong_picture_with_correct_number(self):
        samples = [Image.new('RGB',(48,27),c) for c in ('green','blue')]
        with self.assertRaisesRegex(ValueError,'原稿更接近'):check_match(samples[1],samples,0)
        check_match(samples[0],samples,0)

    def test_repeat(self):
        self.write(self.b,'02','One')
        self.reject('页面内容重复')

    def test_duplicate_plan(self):
        self.plan['pages'][1]['id']='01'
        (self.root/'plan.json').write_text(json.dumps(self.plan))
        self.reject('乱序')

    def test_embedded(self):
        out,plan,_,sizes=assemble(self.root)
        check_output(out,plan)
        self.assertEqual(sizes,[(640,360)]*2)
        self.assertIn('data:image/svg+xml;base64,',out)
        self.assertNotIn('common.css',out)
        self.assertIn(r'\u003c/script>',out)
        self.assertNotIn('show.js',out)
        with self.assertRaisesRegex(ValueError,'页数'):
            check_output(out.replace('"pages":2','"pages":1'),plan)

    def test_unresolved(self):
        (self.folder/'star.svg').unlink()
        self.reject('资源必须')

    def test_no_network(self):
        (self.folder/'common.css').write_text('a{background:url(https://example.org/blob.png)}')
        self.reject('资源必须')

    def test_no_reference_as_art(self):
        (self.folder/'common.css').write_text('a{background:url(../1.png)}')
        self.reject('原稿')

    @unittest.skipUnless(os.getenv('CHECK_RENDER'),'set CHECK_RENDER=1 for Chromium')
    def test_offline_capture(self):
        deliver(self.root)
        self.assertFalse((self.root/'delivery').exists())
        out=self.root/'review'/'draft'
        self.assertEqual(sorted(f.suffix for f in out.iterdir()),['.html','.png'])
        with Image.open(next(out.glob('*.png'))) as image:
            self.assertEqual(image.size,(1332,828))
        with self.assertRaisesRegex(ValueError,'留存'):deliver(self.root)

    @unittest.skipUnless(os.getenv('CHECK_RENDER'),'set CHECK_RENDER=1 for Chromium')
    def test_duplicate_render(self):
        self.write(self.b,'02','One<span hidden>hidden</span>')
        with self.assertRaisesRegex(ValueError,'渲染结果完全相同'):deliver(self.root)
        self.assertFalse((self.root/'delivery').exists())
        self.assertFalse((self.root/'review'/'draft').exists())
