"""Drive the running local Version Lab using a disposable headless browser."""
from pathlib import Path
import base64
import json
import subprocess
import tempfile
import sys
import time
import urllib.request
from websockets.sync.client import connect

ROOT=Path(__file__).resolve().parents[1]
URL="http://127.0.0.1:8002"
BROWSER=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def get(url):
    with urllib.request.urlopen(url,timeout=4) as r:return json.load(r)


def wait(fn,timeout=25):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        try:
            result=fn()
            if result:return result
        except (OSError,ValueError,IndexError):pass
        time.sleep(.2)
    raise RuntimeError("Version lab browser timed out")


def run():
    listing=get(URL+"/api/versions")
    latest=listing["versions"][0]["version"]
    with tempfile.TemporaryDirectory(prefix="chesslab-version-browser-",ignore_cleanup_errors=True) as temp:
        browser=subprocess.Popen([str(BROWSER),"--headless=new","--disable-gpu","--disable-background-networking",
                                  "--disable-sync","--no-first-run",f"--user-data-dir={temp}","--remote-debugging-port=0",
                                  "--window-size=1440,1000",URL], stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            port=wait(lambda:(Path(temp)/"DevToolsActivePort").read_text().splitlines()[0])
            pages=wait(lambda:[p for p in get("http://127.0.0.1:"+port+"/json/list") if p["type"]=="page" and p["url"].startswith(URL)])
            with connect(pages[0]["webSocketDebuggerUrl"],max_size=20_000_000) as ws:
                seq=0
                def call(method,params=None):
                    nonlocal seq
                    seq+=1
                    ws.send(json.dumps({"id":seq,"method":method,"params":params or {}}))
                    while True:
                        event=json.loads(ws.recv(timeout=20))
                        if event.get("id")==seq:
                            if "error" in event:raise RuntimeError(event["error"])
                            return event.get("result",{})
                def js(expr):
                    result=call("Runtime.evaluate",{"expression":expr,"returnByValue":True})
                    if "exceptionDetails" in result:raise RuntimeError(result["exceptionDetails"])
                    return result["result"].get("value")
                def shot(filename):
                    (ROOT/"data"/filename).write_bytes(base64.b64decode(call("Page.captureScreenshot",{"format":"png"})["data"]))
                def frame_ok(version):
                    if not js("document.getElementById('active').textContent.startsWith("+json.dumps(version+" · Running")+")"):return False
                    url=js("document.getElementById('preview').src")
                    tree=call("Page.getFrameTree")["frameTree"]
                    # Chromium may represent cross-origin iframes out-of-process;
                    # verify source, actual health and sidebar selection in any case.
                    return bool(url and get(url+"api/health" if url.endswith("/") else url+"/api/health")["ok"] and js("document.querySelector('.release.active').dataset.version")==version)
                wait(lambda:js("document.querySelectorAll('.release').length")>=len(listing["versions"]))
                for version in (() if "--notes-only" in sys.argv else ("v1.0",latest)):
                    js("document.querySelector('[data-version="+json.dumps(version)+"]').click()")
                    wait(lambda:frame_ok(version),timeout=40)
                    time.sleep(.8)
                    shot("version-lab-"+version+".png")
                    print("Sidebar loaded",version,"from pinned release")
                # Reading release notes must leave the actual selected iframe unchanged.
                before=js("document.getElementById('preview').src")
                selected=get(URL+"/api/versions")["active"]
                assert selected is not None, "Select an idle release before running notes-only smoke"
                js("document.querySelector('[data-notes='+JSON.stringify("+json.dumps(latest)+")+']').click()")
                wait(lambda:js("document.getElementById('notes-dialog').open && document.getElementById('notes-content').textContent.includes('Evidence')"),timeout=25)
                assert js("document.getElementById('preview').src")==before
                assert get(URL+"/api/versions")["active"]==selected
                shot("version-lab-notes.png")
                js("Array.from(document.querySelectorAll('.notes-action')).find(x=>x.textContent==='Read previous notes').click()")
                previous=listing["versions"][1]["version"][1:]
                wait(lambda:js("document.getElementById('notes-title').textContent.includes("+json.dumps(previous)+") && document.getElementById('notes-content').textContent.includes('Evidence') && !document.getElementById('notes-content').textContent.includes('Reading local release history')"))
                assert js("document.getElementById('preview').src")==before
                call("Emulation.setDeviceMetricsOverride",{"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                assert js("document.getElementById('notes-dialog').getBoundingClientRect().right<=innerWidth")
                shot("version-lab-notes-mobile.png")
                js("document.getElementById('notes-close').click()")
                assert js("!document.getElementById('notes-dialog').open")
                print("Release notes: current and previous version, responsive modal, selected release unchanged.")
                for w,h in ((1366,768),(390,844),(320,640)):
                    call("Emulation.setDeviceMetricsOverride",{"width":w,"height":h,"deviceScaleFactor":1,"mobile":w<701})
                    time.sleep(.25)
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    assert js("document.getElementById('preview').getBoundingClientRect().bottom<=innerHeight+2")
                    if w==390:shot("version-lab-mobile.png")
                print("Version Lab: real sidebar switches, healthy iframe URL, responsive viewport.")
        finally:
            browser.terminate()
            try:browser.wait(timeout=10)
            except subprocess.TimeoutExpired:browser.kill()


if __name__=="__main__":
    run()
