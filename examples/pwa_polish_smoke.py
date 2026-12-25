"""Real browser at the GitHub Pages subpath, with no external network."""
import subprocess,sys,time,tempfile,shutil
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import quote
import json
from playwright.sync_api import sync_playwright,expect
from examples.pwa_fixture import main
main()
with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree('mobile/pwa',Path(tmp)/'chronoseed')
    server=subprocess.Popen([sys.executable,'-m','http.server','8769','--bind','127.0.0.1','--directory',tmp],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    base='http://127.0.0.1:8769/chronoseed/'
    try:
        for _ in range(50):
            try:urlopen(base,timeout=1).close();break
            except OSError:time.sleep(.1)
        with sync_playwright() as p:
            b=p.chromium.launch()
            for width,height in [(1440,900),(768,1024),(390,844)]:
                ctx=b.new_context(viewport={'width':width,'height':height})
                page=ctx.new_page();errors=[];external=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:external.append(r.url) if not r.url.startswith('http://127.0.0.1:8769/') else None)
                page.goto(base);page.evaluate('navigator.serviceWorker.ready');page.wait_for_function('navigator.serviceWorker.controller !== null')
                ctx.set_offline(True);page.reload();page.locator('#demo').click();expect(page.locator('#active-count')).to_have_text('7')
                expect(page.locator('#history-count')).to_have_text('3')
                page.locator('#graph-view g[role=button]').first.click();expect(page.locator('#inspection')).to_contain_text('Python')
                page.locator('#query').click();expect(page.locator('#answer')).to_contain_text('Rust')
                page.locator('#theme').click();assert page.locator('html').get_attribute('data-theme')
                page.locator('#reinforce').fill('8');expect(page.locator('#r-value')).to_have_text('8')
                page.keyboard.press('Control+k');expect(page.locator('#question')).to_be_focused()
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
                page.screenshot(path=f'artifacts/pwa/polish-{width}.png',full_page=True)
                page.locator('#lock').click();expect(page.locator('#kernel')).to_have_text('');expect(page.locator('#history-count')).to_have_text('—')
                page.locator('#file').set_input_files('artifacts/pwa/lzma.cseed');page.locator('#secret').fill('fictional-launch-passphrase');page.locator('#mount').click();expect(page.locator('#message')).to_contain_text('--compression zlib',timeout=15000)
                payload={'relay':'https://relay.example','action':'pull','token':'x'*43,'expires_in':900}
                page.goto(base+'#pair='+payload['relay']+'~pull~'+payload['token']+'~900');expect(page.locator('#pair')).not_to_have_value('');assert json.loads(page.locator('#pair').input_value())==payload and 'x'*43 not in page.url
                page.locator('#lock').click();expect(page.locator('#pair')).to_have_value('');ctx.set_offline(False)
                fresh=ctx.new_page();fresh.goto(base+'#pair='+payload['relay']+'~pull~'+payload['token']+'~900');expect(fresh.locator('#pair')).not_to_have_value('');assert json.loads(fresh.locator('#pair').input_value())==payload and 'x'*43 not in fresh.url;fresh.close()
                assert not errors,errors;assert not external,external;ctx.close()
            b.close()
        print('PWA_POLISH_OK desktop/tablet/mobile, offline demo, graph, keyboard, codec and QR fragment')
    finally:server.terminate();server.wait(timeout=10)
