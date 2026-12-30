"""Local headless browser smoke test; uses no real games or GPU inference."""
import base64
import chess
import chess.pgn
import json
import httpx
import os
import re
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT.parent / "chesslab"
BROWSER = Path(os.environ.get("CHESSLAB_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))


def get(url):
    with urllib.request.urlopen(url, timeout=2) as response:
        return response.read()


def wait_for(fn, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = fn()
            if result:
                return result
        except (OSError, ValueError):
            pass
        time.sleep(.2)
    raise RuntimeError("Timed out waiting for local preview")


def run():
    env = os.environ.copy()
    env["CHESSLAB_PUBLIC_DEMO"]="1"
    env["MAX_CONCURRENT_GAMES"]="0"
    runtime_deps=Path(env.get("CHESSLAB_RUNTIME_DEPS",str(ROOT/"data"/"runtime-deps")))
    env.update(PYTHONPATH=os.pathsep.join([str(ROOT),str(runtime_deps)]), PYTHONDONTWRITEBYTECODE="1",
               CHESSLAB_ENGINE_DIR=env.get("CHESSLAB_ENGINE_DIR",str(ORIGINAL / "engines")),
               CHESSLAB_MODEL_DIR=env.get("CHESSLAB_MODEL_DIR",str(ORIGINAL / "model")), CUDA_VISIBLE_DEVICES="-1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    env.pop("DATABASE_URL", None)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env["PORT"] = str(port)
    output = ROOT / "data"
    output.mkdir(exist_ok=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryDirectory(prefix="chesslab-preview-", ignore_cleanup_errors=True) as temp:
        env["CHESSLAB_DB"] = str(Path(temp) / "preview.sqlite3")
        # Keep the routine regression deterministic and avoid polling the public API
        # for every unrelated release. Set CHESSLAB_SMOKE_LIVE_HUB=1 for a real API run.
        live_hub=os.environ.get("CHESSLAB_SMOKE_LIVE_HUB")=="1"
        live_archive=os.environ.get("CHESSLAB_SMOKE_LIVE_ARCHIVE")=="1"
        fixture_code="""
from server import main
from server.hub_source import inspect_hub
from server.archive_preview import inspect_archive_preview
import os,uvicorn,sys
rows=[{'movetext':m,'Result':r,'WhiteElo':1800,'BlackElo':1900} for m,r in [
('1. e4 e5 1-0','1-0'),('1. d4 d5 0-1','0-1'),('1. c4 c5 1/2-1/2','1/2-1/2'),
('1. Nf3 Nf6 1-0','1-0'),('1. b3 b6 0-1','0-1'),('1. g3 g6 1/2-1/2','1/2-1/2')]]
payload={'features':[{'name':k} for k in rows[0]],'rows':[{'row':r,'truncated_cells':[]} for r in rows]}
if os.environ.get('CHESSLAB_SMOKE_LIVE_HUB')!='1':
    main.inspect_hub=lambda source:inspect_hub(source,fetcher=lambda _:payload)
if os.environ.get('CHESSLAB_SMOKE_LIVE_ARCHIVE')!='1':
    from server.hub_source_runtime import hub_row_pgn
    pgn=''.join(hub_row_pgn(row,{'layout':'moves','pgn_column':'movetext','result_column':'Result','white_rating_column':'WhiteElo','black_rating_column':'BlackElo'}) for row in rows).encode()
    main.inspect_archive_preview=lambda source:inspect_archive_preview(source,reader=lambda _:(pgn,False))
uvicorn.run(main.app,host='127.0.0.1',port=int(sys.argv[1]))
"""
        command=[sys.executable,"-B","-c",fixture_code,str(port)]
        server = subprocess.Popen(command,cwd=ROOT,env=env,stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL,creationflags=flags)
        browser = None
        try:
            wait_for(lambda: json.loads(get(url + "/api/health"))["ok"])
            registry = json.loads(get(url + "/api/engines"))["engines"]
            assert len(registry)==1 and registry[0]["id"]=="stockfish" and registry[0]["available"]
            assert json.loads(get(url+"/api/health"))["maxGames"]==0
            browser = subprocess.Popen([str(BROWSER), "--headless=new", "--disable-gpu",
                                        "--disable-background-networking", "--disable-sync", "--no-first-run",
                                        "--no-default-browser-check", f"--user-data-dir={Path(temp)/'browser'}",
                                        "--remote-debugging-port=0", "--window-size=1440,1000", url],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
            devport = wait_for(lambda: (Path(temp) / "browser" / "DevToolsActivePort").read_text().splitlines()[0])
            pages = wait_for(lambda: [p for p in json.loads(get(f"http://127.0.0.1:{devport}/json/list"))
                                      if p["type"] == "page" and p["url"].startswith(url)])
            with connect(pages[0]["webSocketDebuggerUrl"], max_size=20_000_000) as ws:
                seq = 0
                runtime_errors=[]
                qa_results=[]
                expected_version=re.search(r'const APP_VERSION = "(\d+\.\d+)";', (ROOT/"static/app.js").read_text(encoding="utf-8")).group(1)
                def call(method, params=None):
                    nonlocal seq
                    seq += 1
                    ws.send(json.dumps({"id": seq, "method": method, "params": params or {}}))
                    while True:
                        event = json.loads(ws.recv(timeout=30))
                        if event.get("method")=="Runtime.exceptionThrown":
                            runtime_errors.append(event["params"]["exceptionDetails"])
                        if event.get("method")=="Runtime.consoleAPICalled" and event["params"].get("type")=="error":
                            runtime_errors.append({"console_error":event["params"].get("args",[])})
                        if event.get("id") == seq:
                            if "error" in event:
                                raise RuntimeError(event["error"])
                            return event.get("result", {})
                def js(expr):
                    result = call("Runtime.evaluate", {"expression": expr, "returnByValue": True})
                    if "exceptionDetails" in result:
                        raise RuntimeError(result["exceptionDetails"])
                    return result["result"].get("value")
                def shot(name):
                    r = call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
                    (output / name).write_bytes(base64.b64decode(r["data"]))
                call("Runtime.enable")
                def qa_view(name,selector,active=None):
                    assert js("!!document.querySelector("+json.dumps(selector)+")"),name
                    original=js("({w:innerWidth,h:innerHeight,y:scrollY})")
                    for w,h,mobile in ((1440,1000,False),(1024,768,False),(768,1024,True),(390,844,True),(320,640,True)):
                        call("Emulation.setDeviceMetricsOverride",{"width":w,"height":h,"deviceScaleFactor":1,"mobile":mobile})
                        js("window.scrollTo(0,0)");time.sleep(.12)
                        assert js("document.documentElement.scrollWidth<=innerWidth+1"),f"{name}: horizontal overflow at {w}px"
                        assert js("document.querySelector('.version-tag')?.textContent")=="v"+expected_version,f"{name}: incorrect navigation version"
                        assert js("document.querySelectorAll('h1').length")==1,f"{name}: missing or duplicate primary heading"
                        assert js("Array.from(document.images).every(i=>!i.complete||i.naturalWidth>0)"),f"{name}: broken image"
                        if active:
                            assert js("document.querySelector('[aria-current=page]')?.textContent")==active,f"{name}: wrong active navigation"
                            assert js("(()=>{const r=document.querySelector('.research-nav nav').getBoundingClientRect(),a=document.querySelector('[aria-current=page]').getBoundingClientRect();return a.left>=r.left-2&&a.right<=r.right+2})()"),f"{name}: active navigation clipped at {w}px"
                        if name=="overview":
                            assert js("document.querySelector('.dash-footer').textContent.includes("+json.dumps("VERSION "+expected_version)+")"),"Overview footer version mismatch"
                        if w in (1440,390):
                            shot(f"qa-{name}-{w}-top.png")
                            js("window.scrollTo(0,document.documentElement.scrollHeight)");time.sleep(.1)
                            shot(f"qa-{name}-{w}-bottom.png")
                        qa_results.append({"screen":name,"width":w,"version":expected_version,"overflow":False})
                    call("Emulation.setDeviceMetricsOverride",{"width":original["w"],"height":original["h"],"deviceScaleFactor":1,"mobile":original["w"]<=768})
                    js("window.scrollTo(0,"+str(original["y"])+")")
                wait_for(lambda: js("!!document.querySelector('.research-hero')"))
                wait_for(lambda: js("document.getElementById('dashboard-stamp')?.textContent.startsWith('Updated')"))
                assert js("document.querySelectorAll('.dash-indicator').length")==4
                assert js("document.querySelector('.dash-benchmark').textContent.includes('No benchmark results yet')")
                qa_view("overview",".research-hero","Overview")
                shot("preview-home.png")
                assert js("document.querySelectorAll('.nav-item').length")==11
                assert js("document.querySelector('.candidate-badge').textContent.includes('candidate')")==("RELEASE_CANDIDATE=true" in (ROOT/"static/app.js").read_text(encoding="utf-8").replace(" ",""))
                assert js("document.fonts.check('500 14px Inter')")
                for w,h in ((390,844),(320,640)):
                    call("Emulation.setDeviceMetricsOverride",{"width":w,"height":h,"deviceScaleFactor":1,"mobile":True})
                    time.sleep(.15)
                    js("document.querySelector('.nav-toggle').focus()")
                    call("Input.dispatchKeyEvent",{"type":"rawKeyDown","key":" ","code":"Space","windowsVirtualKeyCode":32})
                    call("Input.dispatchKeyEvent",{"type":"keyUp","key":" ","code":"Space","windowsVirtualKeyCode":32})
                    wait_for(lambda:js("document.querySelector('.nav-toggle').getAttribute('aria-expanded')==='true'"))
                    assert js("document.querySelectorAll('.nav-expanded .nav-item').length===11")
                    assert js("document.documentElement.scrollWidth<=innerWidth+1")
                    shot(f"qa-all-tools-{w}.png")
                    call("Input.dispatchKeyEvent",{"type":"rawKeyDown","key":"Escape","code":"Escape","windowsVirtualKeyCode":27})
                    call("Input.dispatchKeyEvent",{"type":"keyUp","key":"Escape","code":"Escape","windowsVirtualKeyCode":27})
                    assert js("document.querySelector('.nav-toggle').getAttribute('aria-expanded')==='false' && document.activeElement===document.querySelector('.nav-toggle')")
                js("document.querySelector('.nav-toggle').click()")
                js("Array.from(document.querySelectorAll('.nav-item')).find(b=>b.textContent==='Data').click()")
                wait_for(lambda:js("document.querySelector('[aria-current=page]')?.textContent==='Data' && !!document.querySelector('.dataset-grid')"))
                assert js("document.querySelector('.nav-toggle').getAttribute('aria-expanded')==='false'")
                js("goHome()")
                wait_for(lambda:js("!!document.querySelector('.research-hero')"))
                call("Emulation.setDeviceMetricsOverride",{"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                print("New navigation: all 11 tools, real Space and Escape, 320/390px menus and actual Data navigation.")


                js("goGraph()");wait_for(lambda:js("!!document.getElementById('graph-template')"))
                js("document.getElementById('graph-template').value='nnue';document.getElementById('graph-template').dispatchEvent(new Event('change'))")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph' && document.querySelectorAll('[data-graph-node]').length>1"))
                js("document.querySelectorAll('[data-graph-node] .graph-card-main')[1].click()")
                wait_for(lambda:js("document.querySelectorAll('.graph-edge-trace').length>0"))
                shot("preview-graph-glow.png")
                call("Emulation.setEmulatedMedia",{"features":[{"name":"prefers-reduced-motion","value":"reduce"}]})
                assert js("parseFloat(getComputedStyle(document.querySelector('.graph-edge-trace')).animationDuration)<=.001")
                call("Emulation.setEmulatedMedia",{"features":[]})
                assert js("!document.getElementById('graph-auto-arrange').disabled")
                # A user can reset a manually moved graph, undo the change, then
                # press Auto arrange again in automatic layout to fit the canvas.
                js("document.querySelector('[data-graph-node] .graph-move-handle').focus()")
                call("Input.dispatchKeyEvent",{"type":"keyDown","key":"ArrowRight","code":"ArrowRight","windowsVirtualKeyCode":39})
                call("Input.dispatchKeyEvent",{"type":"keyUp","key":"ArrowRight","code":"ArrowRight","windowsVirtualKeyCode":39})
                wait_for(lambda:js("document.querySelector('.graph-layout-status')?.textContent.includes('custom')"))
                js("document.getElementById('graph-auto-arrange').click()")
                wait_for(lambda:js("document.querySelector('.graph-layout-status')?.textContent.includes('automatic')"))
                assert js("!document.getElementById('graph-auto-arrange').disabled")
                js("document.getElementById('graph-undo').click()")
                wait_for(lambda:js("document.querySelector('.graph-layout-status')?.textContent.includes('custom')"))
                js("document.getElementById('graph-auto-arrange').click()")
                wait_for(lambda:js("document.querySelector('.graph-layout-status')?.textContent.includes('automatic')"))
                time.sleep(.1)
                js("graphZoom(.15);document.getElementById('graph-auto-arrange').click()")
                time.sleep(.2)
                assert js("!document.getElementById('graph-auto-arrange').disabled")
                assert js("document.querySelector('.graph-layout-status').textContent.includes('automatic')")
                shot("preview-auto-arrange.png")
                # Full-screen is the same editable graph, not a second read-only image.
                js("document.getElementById('graph-fullscreen-open').scrollIntoView({block:'center'})")
                box=js("(()=>{const r=document.getElementById('graph-fullscreen-open').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
                call("Input.dispatchMouseEvent",{"type":"mousePressed","button":"left","buttons":1,"clickCount":1,**box})
                call("Input.dispatchMouseEvent",{"type":"mouseReleased","button":"left","buttons":0,"clickCount":1,**box})
                wait_for(lambda:js("!!document.querySelector('.graph-screen')"))
                assert js("(()=>{const r=document.querySelector('.graph-screen').getBoundingClientRect();return r.x===0&&r.y===0&&r.width===innerWidth&&r.height===innerHeight})()")
                assert js("document.querySelector('.graph-screen.show-library.show-inspector')!==null")
                assert js("document.querySelector('.research-nav').inert")
                before=js("document.querySelectorAll('[data-graph-node]').length")
                js("document.getElementById('graph-add-kind').value='relu';document.querySelector('.graph-palette>.primary').click()")
                wait_for(lambda:js("document.querySelectorAll('[data-graph-node]').length==="+str(before+1)))
                wait_for(lambda:js("document.getElementById('graph-valid').textContent!=='Checking.'"))
                assert js("!!document.querySelector('.graph-screen')")
                js("document.getElementById('graph-node-name').value='Full-screen test layer';document.getElementById('graph-node-name').dispatchEvent(new Event('change'))")
                wait_for(lambda:js("Array.from(document.querySelectorAll('[data-graph-node] strong')).some(e=>e.textContent==='Full-screen test layer')"))
                assert js("document.querySelector('.graph-screen.show-library.show-inspector')!==null")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent!=='Checking.'"))
                js("Array.from(document.querySelectorAll('[data-graph-node]')).find(n=>n.querySelector('strong').textContent==='Full-screen test layer').querySelector('.graph-move-handle').focus()")
                call("Input.dispatchKeyEvent",{"type":"keyDown","key":"ArrowRight","code":"ArrowRight","windowsVirtualKeyCode":39})
                call("Input.dispatchKeyEvent",{"type":"keyUp","key":"ArrowRight","code":"ArrowRight","windowsVirtualKeyCode":39})
                wait_for(lambda:js("document.querySelector('.graph-layout-status').textContent.includes('custom')"))
                js("document.getElementById('graph-auto-arrange').click()")
                wait_for(lambda:js("document.querySelector('.graph-layout-status').textContent.includes('automatic')"))
                js("document.getElementById('graph-full-save').click()")
                wait_for(lambda:js("!!document.querySelector('.graph-inspector .graph-saved')"))
                assert js("!!document.querySelector('.graph-screen')")
                shot("preview-fullscreen-editor.png")
                width=js("document.querySelector('.graph-viewport').clientWidth")
                js("document.getElementById('graph-full-library').click();document.getElementById('graph-full-inspector').click()")
                time.sleep(.25)
                assert js("getComputedStyle(document.querySelector('.graph-palette')).display==='none'&&getComputedStyle(document.querySelector('.graph-inspector')).display==='none'")
                assert js("document.querySelector('.graph-viewport').clientWidth")>width
                assert js("document.querySelectorAll('[data-graph-node]').length")==before+1
                assert js("(()=>{const v=document.querySelector('.graph-viewport').getBoundingClientRect();return Array.from(document.querySelectorAll('[data-graph-node]')).every(n=>{const r=n.getBoundingClientRect();return r.top>=v.top-2&&r.bottom<=v.bottom+2&&r.left>=v.left-2&&r.right<=v.right+2})})()")
                shot("preview-fullscreen-diagram.png")
                qa_view("graph-fullscreen",".graph-screen","Studio")
                call("Emulation.setDeviceMetricsOverride",{"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                time.sleep(.2)
                js("document.getElementById('graph-full-library').click()")
                assert js("getComputedStyle(document.querySelector('.graph-palette')).display!=='none'")
                js("document.getElementById('graph-full-inspector').click()")
                assert js("getComputedStyle(document.querySelector('.graph-palette')).display==='none' && getComputedStyle(document.querySelector('.graph-inspector')).display!=='none'")
                shot("preview-fullscreen-mobile-inspector.png")
                js("document.getElementById('graph-full-inspector').click()")
                js("document.getElementById('graph-fullscreen-close').click()")
                wait_for(lambda:js("!document.querySelector('.graph-screen')&&!document.body.classList.contains('graph-screen-open')"))
                assert js("document.querySelectorAll('[data-graph-node]').length")==before+1
                assert js("!document.querySelector('.research-nav').inert")
                call("Emulation.setDeviceMetricsOverride",{"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                print("Fullscreen editor: expanded canvas, add/edit real layer, collapse panels for screenshot, responsive mobile drawers, exit without losing edits.")
                print("Design-system smoke: real dashboard records, active navigation, selected graph trace and reduced-motion preference; working Auto arrange and undo.")
                # Final release-wide checks: do not ignore browser runtime exceptions.
                assert not runtime_errors, runtime_errors
                (output/"fullscreen-release-qa.json").write_text(json.dumps({"version":expected_version,"screens":qa_results,"runtime_errors":runtime_errors},indent=2),encoding="utf-8")
                print("Release QA:",len(qa_results),"screen/width checks with matching version labels; no uncaught runtime errors.")

        finally:
            if browser is not None:
                browser.terminate()
                try:
                    browser.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    browser.kill()
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    run()
