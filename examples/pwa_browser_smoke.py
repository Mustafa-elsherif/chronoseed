"""Mobile viewport, offline shell and actual encrypted fixture browser flow."""
import subprocess,sys,time,os
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright,expect
from examples.pwa_fixture import main
main();base='http://127.0.0.1:8768';root=Path('mobile/pwa').resolve()
server=subprocess.Popen([sys.executable,'-m','http.server','8768','--bind','127.0.0.1','--directory',str(root)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    for _ in range(50):
        try:urlopen(base,timeout=1).close();break
        except OSError:time.sleep(.1)
    with sync_playwright() as p:
        b=p.chromium.launch();context=b.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True);page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.goto(base)
        page.evaluate('navigator.serviceWorker.ready');page.wait_for_function('navigator.serviceWorker.controller !== null');context.set_offline(True);page.reload();expect(page.locator('h1')).to_contain_text('Your memory')
        page.locator('#file').set_input_files('artifacts/pwa/zlib.cseed');page.locator('#secret').fill('fictional-launch-passphrase');page.locator('#mount').click();expect(page.locator('#state')).to_contain_text('1 active anchors',timeout=15000)
        page.locator('#query').click();expect(page.locator('#answer')).to_contain_text('Rust');expect(page.locator('#kernel')).to_contain_text('Rust');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
        page.screenshot(path='artifacts/pwa/mobile.png',full_page=True);page.locator('#lock').click();expect(page.locator('#kernel')).to_have_text('');assert not errors,errors;b.close()
    print('PWA_BROWSER_OFFLINE_OK')
finally:server.terminate();server.wait(timeout=10)
