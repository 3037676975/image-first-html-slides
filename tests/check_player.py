"""Optional integration test against the official offline Player.html build."""
import argparse
import json
import os
import re
from pathlib import Path

from playwright.sync_api import sync_playwright


def exercise(browser, player, file):
    data = file.read_text(encoding='utf8')
    payload = re.search(r'<script id="deck" type="application/json">(.*?)</script>',data,re.S)
    deck = json.loads(payload[1])
    expected = [slide['name'] for slide in deck['pages']]
    tab = browser.new_page(offline=True,viewport={'width':1366,'height':850})
    tab.set_default_timeout(22000)
    tab.goto(player.resolve().as_uri())
    tab.locator('#welcome').wait_for(state='detached')
    # Create a file drop on the real player without relying on OS automation.
    tab.evaluate("""() => {
        let input=document.createElement('input'); input.id='qa-drop'; input.type='file';
        input.onchange=()=>{
          let dataTransfer=new DataTransfer();dataTransfer.items.add(input.files[0]);
          document.dispatchEvent(new DragEvent('drop',{dataTransfer,bubbles:true,cancelable:true}))
        };
        document.body.append(input)
    }""")
    tab.locator('#qa-drop').set_input_files(file.resolve())
    tab.wait_for_function('s=>document.querySelector("#title").textContent===s',arg=deck['title'][:80])
    tab.wait_for_function('s=>document.querySelector("#toast").textContent===s',arg=f"已导入 {len(expected)} 页")
    labels = tab.locator('#thumbs .thumb strong').all_text_contents()
    assert labels==expected,(labels,expected)
    for i,slide in enumerate(deck['pages']):
        tab.locator('#thumbs .thumb').nth(i).click()
        active = tab.frame_locator('#stage .slide-layer:not([inert]) iframe')
        active.locator('meta[name="slide-id"][content="'+slide['slideId']+'"]').wait_for(state='attached')
        assert tab.locator('#pos').text_content().strip()==f"{i+1} / {len(expected)}"
    tab.locator('#play').click()
    if len(expected)>1:
        tab.keyboard.press('PageUp')
        tab.wait_for_function('s=>document.querySelector("#pos").textContent.trim()===s',
                              arg=f"{len(expected)-1} / {len(expected)}")
    print(file.name, 'OK', labels)
    tab.close()


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('player',type=Path)
    cli.add_argument('files',type=Path,nargs='+')
    args=cli.parse_args()
    with sync_playwright() as api:
        browser=api.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
        for path in args.files:
            exercise(browser,args.player,path)
        browser.close()
