"""Boot and inspect immutable historical releases in a separate local QA lab."""
from pathlib import Path
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.request
from websockets.sync.client import connect
from version_lab import VersionLab

ROOT=Path(__file__).resolve().parents[1]
BROWSER=Path(os.environ.get("CHESSLAB_CHROME",r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
KNOWN_STALE_FOOTERS={f"v3.{n}" for n in range(3,9)}

def get(url):
    with urllib.request.urlopen(url,timeout=4) as r:return json.load(r)

def wait(fn,seconds=30):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            result=fn()
            if result:return result
        except (OSError,ValueError,RuntimeError):pass
        time.sleep(.2)
    raise RuntimeError("Timed out in tag audit")

def run():
    lab=VersionLab(repo=ROOT,workspace=ROOT.parent/"chesslab-qa-tag-tests")
    rows=[]
    with tempfile.TemporaryDirectory(prefix="chesslab-tag-qa-",ignore_cleanup_errors=True) as temp:
        browser=subprocess.Popen([str(BROWSER),"--headless=new","--disable-gpu","--disable-background-networking","--disable-sync",
               "--no-first-run",f"--user-data-dir={temp}","--remote-debugging-port=0","--window-size=1440,1000","about:blank"],
               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            port=wait(lambda:(Path(temp)/"DevToolsActivePort").read_text().splitlines()[0])
            tab=wait(lambda:next((x for x in get(f"http://127.0.0.1:{port}/json/list") if x["type"]=="page"),None))
            with connect(tab["webSocketDebuggerUrl"],max_size=20_000_000) as ws:
                seq=0
                def call(method,params=None):
                    nonlocal seq
                    seq+=1;ws.send(json.dumps({"id":seq,"method":method,"params":params or {}}))
                    while True:
                        event=json.loads(ws.recv(timeout=20))
                        if event.get("id")==seq:
                            if "error" in event:raise RuntimeError(event["error"])
                            return event.get("result",{})
                def js(expression):
                    r=call("Runtime.evaluate",{"expression":expression,"returnByValue":True})
                    if "exceptionDetails" in r:raise RuntimeError(r["exceptionDetails"])
                    return r["result"].get("value")
                for release in reversed(lab.versions()):
                    tag=release["version"]
                    selected=lab.select(tag)["active"]
                    assert selected["commit"]==release["commit"]
                    url=selected["url"]
                    call("Page.navigate",{"url":url})
                    wait(lambda:js("location.origin==="+json.dumps(url)+" && document.querySelector('#app')?.children.length>0"))
                    version,footer=js("[document.querySelector('.version-tag')?.textContent||null,document.querySelector('.dash-footer')?.textContent||null]")
                    assert version==tag if tuple(map(int,tag[1:].split(".")))>=(2,0) else version is None,(tag,version)
                    if footer:
                        expected="VERSION "+("3.2" if tag in KNOWN_STALE_FOOTERS else tag[1:])
                        assert expected in footer,(tag,footer)
                    elif tuple(map(int,tag[1:].split(".")))>=(3,1):
                        raise AssertionError((tag,"Missing overview footer"))
                    health=get(url+"/api/health")
                    assert health["ok"]
                    rows.append({"tag":tag,"commit":selected["commit"],"ui_label":version,"overview_footer":footer,"known_stale_footer":tag in KNOWN_STALE_FOOTERS,"health":True})
                    print("Tag",tag,"healthy; UI",version,"known historical footer issue" if tag in KNOWN_STALE_FOOTERS else "labels consistent",flush=True)
        finally:
            browser.terminate()
            try:browser.wait(timeout=10)
            except subprocess.TimeoutExpired:browser.kill()
            lab.close()
    target=ROOT/"data";target.mkdir(exist_ok=True)
    (target/"qa-tag-audit.json").write_text(json.dumps(rows,indent=2),encoding="utf-8")
    print("Tag audit complete:",len(rows),"actual independently launched releases.",flush=True)

if __name__=="__main__":run()
