"""Local headless browser smoke test; uses no real games or GPU inference."""
import base64
import chess
import chess.pgn
import json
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
            models = next(e["models"] for e in registry if e["id"] == "alphazero")
            assert len(models) >= 2, "Need at least two local checkpoints for the browser comparison test."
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
                js("document.querySelector('button[onclick=\"goCatalog()\"]').click()")
                wait_for(lambda: js("document.querySelectorAll('.model-card').length>0"))
                print("Model library cards:", js("document.querySelectorAll('.model-card').length"))
                qa_view("models",".model-card","Models")
                assert js("Array.from(document.querySelectorAll('.model-card[data-model-file]')).filter(c=>c.dataset.modelFile).every(c=>!c.querySelector('h2').textContent.includes('.pt') && c.querySelector('.model-technical code').textContent===c.dataset.modelFile)")
                assert js("Array.from(document.querySelectorAll('.catalog-group h2')).some(h=>h.textContent==='Saved chess AI models')")
                qa_view("model-library-labelled",".catalog-grid","Models")
                shot("preview-models.png")
                js("Array.from(document.querySelectorAll('.model-card')).find(c=>c.dataset.modelFile===" + json.dumps(models[0]) + ").querySelector('button').click()")
                wait_for(lambda: js("!!document.getElementById('modelA')"))
                assert js("document.getElementById('modelA').value") == models[0]
                assert js("!document.getElementById('modelA').selectedOptions[0].textContent.includes('.pt')")
                assert js("document.getElementById('modelA-file').textContent.includes("+json.dumps(models[0])+")")
                js("document.getElementById('engB').value='alphazero'; document.getElementById('engB').dispatchEvent(new Event('change'))")
                js("document.getElementById('modelB').value=" + json.dumps(models[1]) + "; document.getElementById('modelB').dispatchEvent(new Event('change'))")
                assert js("document.getElementById('modelA').value") == models[0]
                assert js("document.getElementById('modelB').value") == models[1]
                qa_view("compare",".comparison-setup","Compare")
                shot("preview-compare.png")
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                assert js("document.documentElement.scrollWidth <= innerWidth")
                shot("preview-compare-mobile.png")
                js("goHome()")
                wait_for(lambda: js("!!document.querySelector('.research-hero')"))
                assert js("document.documentElement.scrollWidth <= innerWidth")
                shot("preview-mobile.png")
                for w,h in ((320,640),(360,800),(768,1024)):
                    call("Emulation.setDeviceMetricsOverride", {"width":w,"height":h,"deviceScaleFactor":1,"mobile":True})
                    assert js("document.documentElement.scrollWidth <= innerWidth"), f"Home overflow at {w}"
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                print("Browser smoke passed: model catalog, two checkpoint selection, desktop/mobile layout.")
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                # Real pass-and-play in the isolated temporary database.
                js("openSetup('pass_and_play'); setForm('autoRotate',false); setForm('eval',false)")
                qa_view("local-setup",".setup")
                js("startGame()")
                wait_for(lambda: js("!!document.querySelector('.play-board')"))
                time.sleep(.6)
                js("window.clockBoard = document.querySelector('.play-board')")
                time.sleep(1.1)
                assert js("window.clockBoard === document.querySelector('.play-board')"), "Clock updates rebuilt board"
                js("window.moveAnimations=[]; window.nativeAnimate=Element.prototype.animate; Element.prototype.animate=function(frames,opts){if(this.classList.contains('piece'))window.moveAnimations.push(frames[0].transform);return window.nativeAnimate.call(this,frames,opts)}")
                def square_xy(sq):
                    return js(f"(()=>{{const r=document.querySelector('[data-sq={chr(34)}{sq}{chr(34)}]').getBoundingClientRect(); return {{x:r.x+r.width/2,y:r.y+r.height/2}}}})()")
                def mouse(sq,hold=.04):
                    pt=square_xy(sq)
                    call("Input.dispatchMouseEvent", {"type":"mousePressed","button":"left","buttons":1,"clickCount":1,**pt})
                    time.sleep(hold)
                    call("Input.dispatchMouseEvent", {"type":"mouseReleased","button":"left","buttons":0,"clickCount":1,**pt})
                def touch(sq):
                    pt=square_xy(sq)
                    call("Input.dispatchTouchEvent", {"type":"touchStart","touchPoints":[pt]})
                    time.sleep(.07)
                    call("Input.dispatchTouchEvent", {"type":"touchEnd","touchPoints":[]})
                js("window.sourceSquare=document.querySelector('[data-sq=\"12\"]');window.destinationSquare=document.querySelector('[data-sq=\"28\"]')")
                # Hold across repeated websocket updates, then release on the same target.
                mouse(12,hold=.9)
                assert js("document.querySelector('[data-sq=\"28\"] .dot') !== null")
                assert js("window.sourceSquare===document.querySelector('[data-sq=\"12\"]')")
                assert js("window.destinationSquare===document.querySelector('[data-sq=\"28\"]')")
                mouse(28,hold=.9)
                wait_for(lambda: js("document.querySelector('.game-status').textContent.includes('e2 to e4')"))
                assert js("document.querySelector('[data-sq=\"28\"] .piece').alt === 'P'")
                assert js("document.querySelectorAll('.play-board .last').length") == 2
                assert js("window.moveAnimations.length") == 1
                assert js("window.moveAnimations[0] !== 'translate(0px,0px)'")
                js("window.clockBoard = document.querySelector('.play-board')")
                time.sleep(.8)
                assert js("window.clockBoard === document.querySelector('.play-board')")
                qa_view("local-game",".play-board")
                shot("preview-play.png")
                # Play consecutive legal moves, castling must animate both king and rook.
                def move(source,dest,uci):
                    mouse(source); mouse(dest)
                    wait_for(lambda: js("document.querySelector('.game-status').textContent.includes("+json.dumps(uci)+")"))
                # Physical desktop drag, from black's pawn to a legal destination.
                a,b=square_xy(52),square_xy(36)
                call("Input.dispatchMouseEvent", {"type":"mousePressed","button":"left","buttons":1,"clickCount":1,**a})
                call("Input.dispatchMouseEvent", {"type":"mouseMoved","button":"left","buttons":1,**b})
                assert js("!!document.querySelector('.drag-ghost')"), "Mouse drag ghost missing"
                call("Input.dispatchMouseEvent", {"type":"mouseReleased","button":"left","buttons":0,"clickCount":1,**b})
                wait_for(lambda: js("document.querySelector('.game-status').textContent.includes('e7 to e5')"))
                assert js("!document.querySelector('.drag-ghost')")
                # Real touch taps in mobile viewport, with auto-rotate off.
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                call("Emulation.setTouchEmulationEnabled", {"enabled":True,"maxTouchPoints":1})
                touch(6)
                wait_for(lambda: js("!!document.querySelector('[data-sq=\"21\"] .dot')"))
                touch(21)
                wait_for(lambda: js("document.querySelector('.game-status').textContent.includes('g1 to f3')"))
                # Touch drag a black knight, visibly follows finger and drops on c6.
                a,b=square_xy(57),square_xy(42)
                call("Input.dispatchTouchEvent", {"type":"touchStart","touchPoints":[a]})
                call("Input.dispatchTouchEvent", {"type":"touchMove","touchPoints":[{"x":(a["x"]+b["x"])/2,"y":(a["y"]+b["y"])/2}]})
                wait_for(lambda:js("!!document.querySelector('.drag-ghost')"))
                call("Input.dispatchTouchEvent", {"type":"touchMove","touchPoints":[b]})
                shot("preview-touch-drag.png")
                call("Input.dispatchTouchEvent", {"type":"touchEnd","touchPoints":[]})
                wait_for(lambda: js("document.querySelector('.game-status').textContent.includes('b8 to c6')"))
                assert js("!document.querySelector('.drag-ghost')")
                call("Emulation.setTouchEmulationEnabled", {"enabled":False})
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                move(5,26,"f1 to c4")
                move(62,45,"g8 to f6")
                js("window.moveAnimations=[]")
                move(4,6,"e1 to g1")
                assert js("window.moveAnimations.length")==2, "Castling must animate both pieces"
                assert js("document.querySelector('[data-sq=\"6\"] .piece').alt")=="K"
                assert js("document.querySelector('[data-sq=\"5\"] .piece').alt")=="R"
                call("Emulation.setEmulatedMedia", {"features":[{"name":"prefers-reduced-motion","value":"reduce"}]})
                js("window.moveAnimations=[]")
                move(45,28,"f6 to e4")
                assert js("window.moveAnimations.length")==0
                assert js("document.querySelector('[data-sq=\"28\"] .piece').alt")=="n"
                assert js("document.querySelectorAll('.play-board .last').length")==2
                call("Emulation.setEmulatedMedia", {"features":[]})
                assert js("document.querySelector('[data-captures=black]').dataset.advantage")== "1"
                assert js("document.querySelectorAll('[data-captures=black] .captured-piece').length")==1
                assert js("document.querySelector('[data-captures=black] .material-advantage').textContent")=="+1"
                assert js("document.querySelector('[data-captures=black] img').src.endsWith('/wP.svg')")
                assert js("document.querySelectorAll('[data-captures=white] .captured-piece').length")==0
                js("send({type:'set_eval',on:true})")
                wait_for(lambda:js("!!document.querySelector('.evalbar')"))
                def aligned_eval():
                    return js("(()=>{const a=document.querySelector('.evalbar').getBoundingClientRect(),b=document.querySelector('.play-board').getBoundingClientRect();return Math.abs(a.top-b.top)<2 && Math.abs(a.bottom-b.bottom)<2})()")
                assert aligned_eval(), "Evaluation bar not aligned with the board"
                assert js("getComputedStyle(document.querySelector('.evalbar .black')).backgroundColor")== "rgb(74, 83, 80)"
                shot("preview-eval-captures.png")
                js("flipGame()")
                assert js("document.querySelector('.evalbar').classList.contains('flipped')")
                assert js("document.querySelectorAll('.playerbar')[0].querySelector('[data-captures=white]')!==null")
                js("flipGame()")
                call("Emulation.setDeviceMetricsOverride",{"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                assert aligned_eval()
                shot("preview-eval-captures-mobile.png")
                call("Emulation.setDeviceMetricsOverride",{"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                js("send({type:'set_eval',on:false})")
                wait_for(lambda:js("!document.querySelector('.evalbar')"))
                # Replay remains anchored across clock snapshots and Live restores the position.
                js("viewPly(1)")
                wait_for(lambda: js("document.querySelector('.game-status').textContent.includes('REPLAY')"))
                time.sleep(.7)
                assert js("document.querySelector('.game-status').textContent.includes('e2 to e4')")
                assert js("document.querySelectorAll('.captured-piece').length")==0
                js("document.querySelector('.replay-buttons button:nth-child(3)').click()")
                wait_for(lambda: js("document.querySelector('.game-status').textContent.includes('f6 to e4')"))
                assert js("document.querySelector('[data-captures=black]').dataset.advantage")== "1"
                shot("preview-play-castle.png")
                for w,h,mobile in ((1366,768,False),(1024,768,False),(768,1024,True),(360,800,True),(320,640,True),(412,915,True)):
                    call("Emulation.setDeviceMetricsOverride", {"width":w,"height":h,"deviceScaleFactor":1,"mobile":mobile})
                    assert js("document.documentElement.scrollWidth <= innerWidth"), f"Game overflow at {w}x{h}"
                    assert js("document.querySelector('.play-board').getBoundingClientRect().right <= innerWidth")
                    if not mobile:
                        assert js("document.querySelector('.play-board').getBoundingClientRect().bottom <= innerHeight"), f"Play board below fold at {w}x{h}"
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                js("flipGame()")
                assert js("document.querySelector('.play-board .sq').dataset.sq === '7'")
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                assert js("document.documentElement.scrollWidth <= innerWidth")
                shot("preview-play-mobile.png")
                js("send({type:'resign'})")
                wait_for(lambda: js("!!document.querySelector('.overlay')"))
                js("goHome()")
                wait_for(lambda: js("!!document.querySelector('.research-hero')"))
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                # CPU-only human vs Stockfish.
                js("openSetup('vs_engine'); setForm('engineId','stockfish'); setForm('level',0); setForm('side','white'); setForm('eval',false)")
                qa_view("computer-setup",".setup")
                js("startGame()")
                wait_for(lambda: js("!!document.querySelector('.play-board')"))
                time.sleep(.5)
                mouse(12); mouse(28)
                wait_for(lambda: js("document.querySelector('.game-side .chip').textContent.includes('2 plies')"),timeout=20)
                assert js("document.querySelectorAll('.play-board .last').length") == 2
                qa_view("computer-game",".play-board")
                shot("preview-vs-cpu.png")
                js("send({type:'resign'})")
                wait_for(lambda: js("!!document.querySelector('.overlay')"))
                js("goHome()")
                wait_for(lambda: js("!!document.querySelector('.research-hero')"))
                print("Pass-and-play + Stockfish smoke: real held mouse taps across clock updates, drag, mobile touch, animations, flip and responsive layout.")
                # Real installed neural checkpoints in the arena, isolated CPU Instant mode.
                js("openSetup('arena')")
                for side,model in (("A",models[0]),("B",models[-1])):
                    js(f"document.getElementById('eng{side}').value='alphazero';document.getElementById('eng{side}').dispatchEvent(new Event('change'))")
                    js("document.getElementById('model"+side+"').value="+json.dumps(model)+";document.getElementById('model"+side+"').dispatchEvent(new Event('change'))")
                    js("setForm('level"+side+"',0)")
                js("setForm('eval',false);setForm('colors','a_white');startGame()")
                wait_for(lambda:js("!!document.querySelector('.play-board')"),timeout=120)
                wait_for(lambda:js("Number.parseInt(document.querySelector('.game-side .chip')?.textContent)>=2"),timeout=120)
                assert js("document.querySelector('.game-side .err').textContent")==""
                qa_view("neural-arena",".play-board","Compare")
                js("send({type:'resign'})")
                wait_for(lambda:js("!!document.querySelector('.overlay')"),timeout=60)
                js("goHome()")
                wait_for(lambda:js("!!document.querySelector('.research-hero')"))
                # Archive UI and actual persisted PGN, keyboard-accessible history.
                js("goHistory()")
                wait_for(lambda:js("document.querySelectorAll('.history-card').length>=3"))
                qa_view("history",".history-card","History")
                js("document.querySelector('[data-history-id]').click()")
                wait_for(lambda:js("!!document.querySelector('.history-pgn')"))
                pgn=js("document.querySelector('.history-pgn').textContent")
                parsed=chess.pgn.read_game(__import__('io').StringIO(pgn))
                assert parsed and not parsed.errors and len(list(parsed.mainline_moves()))>=2
                qa_view("history-pgn",".history-pgn","History")
                archive_downloads=Path(temp)/"archive-downloads";archive_downloads.mkdir()
                call("Browser.setDownloadBehavior",{"behavior":"allow","downloadPath":str(archive_downloads)})
                js("document.getElementById('download-pgn').click()")
                archived_file=wait_for(lambda:next(iter(archive_downloads.glob("*.pgn")),None),timeout=20)
                assert archived_file.read_text(encoding="utf-8").replace("\r\n","\n")==pgn
                js("document.getElementById('copy-pgn').click()")
                wait_for(lambda:js("document.getElementById('history-copy-status').textContent.length>0"))
                js("goHome()")
                wait_for(lambda:js("!!document.querySelector('.research-hero')"))
                print("Real CPU neural arena and completed archive PGN checked.")

                js("document.querySelector('button[onclick=\"goBenchmarks()\"]').click()")
                wait_for(lambda: js("!!document.getElementById('benchEngA')"))
                for side in ("A","B"):
                    js(f"document.getElementById('benchEng{side}').value='stockfish'; document.getElementById('benchEng{side}').dispatchEvent(new Event('change'))")
                    js(f"document.getElementById('benchLevel{side}').value='0'; document.getElementById('benchLevel{side}').dispatchEvent(new Event('change'))")
                js("document.getElementById('benchPlies').value='40'; document.getElementById('benchPlies').dispatchEvent(new Event('change'))")
                js("document.getElementById('benchOpening').value='mixed-openings-v1';document.getElementById('benchOpening').dispatchEvent(new Event('change'))")
                js("document.getElementById('benchGames').value='4';document.getElementById('benchGames').dispatchEvent(new Event('change'))")
                assert js("document.querySelectorAll('.opening-plan-grid article').length")==2
                assert js("document.querySelector('.opening-plan-grid').textContent.includes('Sicilian Defense')")
                js("document.getElementById('benchGames').value='2';document.getElementById('benchGames').dispatchEvent(new Event('change'))")
                assert js("document.querySelectorAll('.opening-plan-grid article').length")==1
                qa_view("benchmark-setup",".benchmark-config","Benchmarks")
                shot("preview-benchmarks.png")
                js("document.querySelector('button[onclick=\"startBenchmark()\"]').click()")
                wait_for(lambda: js("!!document.querySelector('.spectator-section .board')"),timeout=20)
                assert js("document.querySelectorAll('.spectator-section .sq').length") == 64
                assert js("document.querySelectorAll('.spectator-section button[data-sq]').length") == 0
                shot("preview-benchmark-live.png")
                def finished():
                    runs=json.loads(get(url+"/api/benchmarks"))["runs"]
                    if not runs or runs[0]["status"] in ("queued","running"): return None
                    return json.loads(get(url+"/api/benchmarks/"+runs[0]["id"]))
                run=wait_for(finished,timeout=75)
                assert run["status"]=="completed", run
                assert len(run["games"])==2
                assert [g["a_color"] for g in run["games"]]==["white","black"]
                assert run["opening_suite"]=="mixed-openings-v1"
                assert run["games"][0]["opening"]==run["games"][1]["opening"]==run["opening_plan"][0]
                assert run["opening_plan"][0]["book_plies"]==6
                assert all(g["engine_plies"]<=40 and g["plies"]-g["engine_plies"]==6 for g in run["games"])
                assert not run["summary"]["errors"]
                assert sum(run["summary"][k] for k in ("a_wins","b_wins","draws","truncated"))==2
                assert run["engine_a"]["artifact"]["sha256"]==run["engine_b"]["artifact"]["sha256"]
                wait_for(lambda: js("!!document.querySelector('.benchmark-metrics') && Array.from(document.querySelectorAll('.benchmark-result h2')).some(x=>x.textContent.includes('2 / 2'))"))
                assert run["spectator"] == run["games"][-1]["position"]
                assert js("document.querySelector('.spectator-ply').textContent") == f"Ply {run['spectator']['ply']}"
                wait_for(lambda: js("!!document.getElementById('benchmarkReplayGame')"))
                js("document.getElementById('benchmarkReplayGame').value='1'; document.getElementById('benchmarkReplayGame').dispatchEvent(new Event('change'))")
                wait_for(lambda: js("!!document.querySelector('#brPosition')"))
                assert js("document.querySelectorAll('.benchmark-replay-board .sq').length")==64
                assert js("document.getElementById('brPosition').textContent") == f"Ply 0 / {run['games'][0]['plies']}"
                js("document.getElementById('brNext').click()")
                assert js("document.querySelectorAll('.benchmark-replay-board .last').length")==2
                assert js("document.getElementById('brSlider').value") == "1"
                assert js("document.querySelector('[data-replay-ply=\"1\"]').textContent.includes('Book')")
                assert js("document.querySelector('.benchmark-replay').textContent.includes('prescribed plies')")

                js("document.getElementById('brLast').click()")
                expected = chess.Board(run["games"][0]["position"]["fen"])
                labels = js("Array.from(document.querySelectorAll('.benchmark-replay-board .sq')).map(s=>s.getAttribute('aria-label'))")
                assert set(labels) == {chess.square_name(i)+" "+(expected.piece_at(i).symbol() if expected.piece_at(i) else "empty") for i in chess.SQUARES}
                js("document.querySelector('.benchmark-replay button[onclick=\"flipBenchmarkReplay()\"]').click()")
                assert js("document.querySelector('.benchmark-replay-board .sq').dataset.sq === '7'")
                js("document.getElementById('benchmarkReplayGame').value='2'; document.getElementById('benchmarkReplayGame').dispatchEvent(new Event('change'))")
                wait_for(lambda: js("document.querySelector('.benchmark-replay .spectator-details .eyebrow')?.textContent.includes('GAME 2 / A AS BLACK')"))
                assert js("document.getElementById('brSlider').value")=="0"
                assert js("document.querySelector('.pair-evidence').textContent.includes('Fully scored pairs')")
                js("document.querySelector('.benchmark-replay').scrollIntoView()")
                qa_view("benchmark-replay",".benchmark-replay","Benchmarks")
                shot("preview-benchmark-replay.png")
                qa_view("benchmark-result",".benchmark-result","Benchmarks")
                shot("preview-benchmark-results.png")
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                assert js("document.documentElement.scrollWidth <= innerWidth")
                shot("preview-benchmark-mobile.png")
                for w,h in ((320,640),(360,800),(768,1024)):
                    call("Emulation.setDeviceMetricsOverride", {"width":w,"height":h,"deviceScaleFactor":1,"mobile":True})
                    assert js("document.documentElement.scrollWidth <= innerWidth"), f"Benchmark overflow at {w}"
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                print("CPU-only benchmark smoke: two Stockfish games, colors balanced, truthful outcomes:", run["summary"])
                # Clone a recorded configuration, make one deliberate change, then start a new run.
                source=run
                js("document.querySelector('button[onclick=\"reuseBenchmark()\"]').click()")
                wait_for(lambda:js("!!document.querySelector('.reuse-panel') && !!document.getElementById('benchOpening')"))
                assert js("document.getElementById('benchOpening').value")=="mixed-openings-v1"
                assert js("document.getElementById('benchPlies').value")=="40"
                assert js("document.getElementById('benchEngA').value")=="stockfish"
                assert js("document.getElementById('benchLevelB').value")=="0"
                assert js("document.getElementById('benchmark-reuse-changes').textContent.includes('No configuration changes')")
                assert not json.loads(get(url+"/api/benchmarks"))["active"]
                js("document.getElementById('benchLevelB').value='1';document.getElementById('benchLevelB').dispatchEvent(new Event('change'))")
                assert js("document.getElementById('benchmark-reuse-changes').textContent.includes('B strength preset') && document.getElementById('benchmark-reuse-changes').textContent.includes('Casual')")
                js("document.querySelector('.reuse-panel').scrollIntoView({block:'center'})")
                shot("preview-benchmark-reuse.png")
                js("document.querySelector('button[onclick=\"startBenchmark()\"]').click()")
                def followup_finished():
                    item=finished()
                    return item if item and item["id"]!=source["id"] else None
                run=wait_for(followup_finished,timeout=75)
                assert run["status"]=="completed" and run["lineage"]["source_id"]==source["id"]
                assert run["lineage"]["changes"]==[{"field":"b.level","before":0,"after":1}]
                assert run["lineage"]["artifact_comparison"]=={"a":"unchanged","b":"unchanged"}
                assert json.loads(get(url+"/api/benchmarks/"+source["id"]))==source
                wait_for(lambda:js("document.querySelector('.reuse-panel')?.textContent.includes('Compared with source run')"))
                assert js("document.querySelector('.reuse-panel').textContent.includes('Identical primary SHA-256')")
                js("document.querySelector('.reuse-panel').scrollIntoView({block:'center'})")
                qa_view("benchmark-lineage",".reuse-panel","Benchmarks")
                shot("preview-benchmark-lineage.png")
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                assert js("document.documentElement.scrollWidth<=innerWidth")
                shot("preview-benchmark-lineage-mobile.png")
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                print("Benchmark follow-up lineage: source unchanged, one changed setting and actual SHA-256 equality.")
                js("document.querySelector('button[onclick=\"goDiagnostics()\"]').click()")
                wait_for(lambda: js("!!document.querySelector('.diag-suite')"))
                for side in ("A","B"):
                    js(f"document.getElementById('benchEng{side}').value='stockfish'; document.getElementById('benchEng{side}').dispatchEvent(new Event('change'))")
                    js(f"document.getElementById('benchLevel{side}').value='0'; document.getElementById('benchLevel{side}').dispatchEvent(new Event('change'))")
                qa_view("diagnostic-setup",".diag-suite","Diagnostics")
                shot("preview-diagnostics.png")
                js("document.querySelector('button[onclick=\"startDiagnostic()\"]').click()")
                def diagnostic_finished():
                    runs=json.loads(get(url+"/api/diagnostics"))["runs"]
                    if not runs or runs[0]["status"] in ("queued","running"):return None
                    return json.loads(get(url+"/api/diagnostics/"+runs[0]["id"]))
                result=wait_for(diagnostic_finished,timeout=60)
                assert result["status"]=="completed",result
                assert len(result["positions"])==8
                for side in ("a","b"):
                    assert result["summary"][side]["tested"]==8
                    assert result["summary"][side]["illegal"]==result["summary"][side]["error"]==0
                wait_for(lambda: js("!!document.querySelector('.diag-board') && document.querySelector('.diag-progress strong').textContent.includes('8 / 8')"))
                assert js("document.querySelectorAll('.diag-square').length")==64
                js("document.querySelector('button[onclick=\"diagMode(\\'expected\\')\"]').click()")
                assert js("document.querySelectorAll('.diag-highlight').length")==2
                js("document.querySelector('button[onclick=\"diagSelect(1)\"]').click()")
                assert js("document.querySelector('.diag-evidence h3').textContent.includes('black')")
                qa_view("diagnostic-result",".diag-evidence","Diagnostics")
                shot("preview-diagnostic-results.png")
                js("document.querySelector(\".diag-evidence\").scrollIntoView({block:\"center\"})")
                shot("preview-diagnostic-replay.png")
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                assert js("document.documentElement.scrollWidth <= innerWidth")
                shot("preview-diagnostic-mobile.png")
                print("CPU-only diagnostic smoke: 8 positions per engine, verified replay, desktop/mobile:",result["summary"])

                # Run both new exact suites with real installed CPU Stockfish.
                for suite in ("mate-in-two-v1","defend-mate-v1"):
                    previous=result["id"]
                    js("document.querySelector('button[onclick=\"newDiagnostic()\"]').click()")
                    wait_for(lambda:js("!!document.querySelector('.diag-suite-picker')"))
                    js("chooseDiagSuite("+json.dumps(suite)+")")
                    assert js("document.querySelector('.diag-suite .chip').textContent")=="6 positions"
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    js("window.scrollTo(0,0)");shot("preview-"+suite+"-setup.png")
                    js("document.querySelector('button[onclick=\"startDiagnostic()\"]').click()")
                    def new_result():
                        run=diagnostic_finished()
                        return run if run and run["id"]!=previous else None
                    result=wait_for(new_result,timeout=60)
                    assert result["status"]=="completed" and result["suite"]==suite and len(result["positions"])==6
                    for side in ("a","b"):
                        assert result["summary"][side]["tested"]==6
                        assert result["summary"][side]["illegal"]==result["summary"][side]["error"]==0
                    wait_for(lambda:js("document.querySelector('.diag-progress strong')?.textContent==='6 / 6 positions'"))
                    if suite=="mate-in-two-v1":
                        assert js("!!document.querySelector('.diag-proof')")
                        qa_view("diagnostic-proof",".diag-proof","Diagnostics")
                        js("diagMode('proof_mate')")
                        assert js("document.querySelectorAll('.diag-highlight').length")==2
                        final=chess.Board(result["positions"][0]["expected"][0]["proof"][0]["mate"]["fen"])
                        expected_pieces={p.symbol()+" "+chess.square_name(i) for i,p in final.piece_map().items()}
                        assert set(js("Array.from(document.querySelectorAll('.diag-square img')).map(x=>x.alt)"))==expected_pieces
                    else:
                        assert js("document.querySelector('.diag-detail').textContent.includes('prevents the opponent')")
                    js("document.querySelector('.diag-evidence').scrollIntoView({block:'center'})")
                    shot("preview-"+suite+"-evidence.png")
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                    js("document.querySelector('.diag-evidence').scrollIntoView({block:'center'})")
                    shot("preview-"+suite+"-desktop.png")
                    call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                    print("Exact diagnostic suite:",suite,result["summary"])
                # Model Studio: visual template, inspector edits, server validation and immutable revisions.
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})

                # Free-form editor is now the default Studio, with exact SONOX retained separately.
                js("document.querySelector('button[onclick=\"goGraph()\"]').click()")
                wait_for(lambda: js("!!document.querySelector('#graph-valid') && document.querySelector('#graph-valid').textContent!=='Checking…'"))
                assert js("document.querySelectorAll('[data-graph-node]').length")==0
                def add(kind,count):
                    js("document.getElementById('graph-add-kind').value="+json.dumps(kind)+"; document.querySelector('.graph-palette>.primary').click()")
                    wait_for(lambda:js(f"document.querySelectorAll('[data-graph-node]').length==={count} && document.querySelector('#graph-valid').textContent!=='Checking…'"))
                    return js("document.querySelector('.graph-selected').dataset.graphNode")
                x=add("input",1);conv=add("conv2d",2)
                select="param-"+conv+"-channels"
                js("document.getElementById("+json.dumps(select)+").value='32'; document.getElementById("+json.dumps(select)+").dispatchEvent(new Event('change'))")
                wait_for(lambda:js("document.querySelector('.graph-selected code').textContent==='32 × 8 × 8'"))
                pool1=add("global_avg",3);dense=add("dense",4);out=add("output",5)
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph'"))
                def select_node(id):
                    js("document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(id)+")+'] .graph-card-main').click()")
                select_node(conv);pool2=add("global_avg",6)
                select_node(pool1);merge=add("concat",7)
                # Wire a second branch using actual visible OUT and IN buttons.
                def port(id,direction):
                    js("document.querySelector('[aria-label='+JSON.stringify("+json.dumps(direction+" "+id)+")+']').click()")
                    wait_for(lambda:js("document.getElementById('graph-valid').textContent!=='Checking…'"))
                port(pool2,"Connect from");port(merge,"Connect to")
                wait_for(lambda:js("document.querySelector('.graph-selected code').textContent==='64'"))
                port(merge,"Connect from");port(dense,"Connect to")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph'"))
                assert js("document.querySelectorAll('#graph-edges path').length")>=7

                # Reversible structural edits: deleting a shared layer must restore every edge on undo.
                before_total=js("document.getElementById('graph-total').textContent")
                select_node(merge)
                js("document.querySelector('.graph-remove').click()")
                wait_for(lambda:js("document.querySelectorAll('[data-graph-node]').length===6 && document.getElementById('graph-valid').textContent!=='Checking.'"))
                js("document.getElementById('graph-undo').click()")
                wait_for(lambda:js("document.querySelectorAll('[data-graph-node]').length===7 && document.getElementById('graph-valid').textContent==='Valid graph'"))
                assert js("document.getElementById('graph-total').textContent")==before_total
                assert js("document.getElementById('graph-history-message').textContent.includes('Undid Remove')")
                js("document.getElementById('graph-redo').click()")
                wait_for(lambda:js("document.querySelectorAll('[data-graph-node]').length===6"))
                js("document.querySelector('.graph-viewport').focus()")
                call("Input.dispatchKeyEvent",{"type":"keyDown","key":"z","code":"KeyZ","modifiers":2,"windowsVirtualKeyCode":90})
                call("Input.dispatchKeyEvent",{"type":"keyUp","key":"z","code":"KeyZ","modifiers":2,"windowsVirtualKeyCode":90})
                wait_for(lambda:js("document.querySelectorAll('[data-graph-node]').length===7 && document.getElementById('graph-valid').textContent==='Valid graph'"))
                assert js("!document.getElementById('graph-redo').disabled")
                # New edits after undo invalidate the abandoned redo branch.
                select_node(conv)
                js("document.getElementById("+json.dumps(select)+").value='48'; document.getElementById("+json.dumps(select)+").dispatchEvent(new Event('change'))")
                wait_for(lambda:js("document.querySelector('.graph-selected code').textContent.replaceAll(String.fromCharCode(215),'x')==='48 x 8 x 8'"))
                assert js("document.getElementById('graph-redo').disabled")
                js("document.getElementById('graph-undo').click()")
                wait_for(lambda:js("document.querySelector('.graph-selected code').textContent.replaceAll(String.fromCharCode(215),'x')==='32 x 8 x 8'"))
                assert js("document.getElementById('graph-total').textContent")==before_total
                # View navigation changes the screen only, not tensor calculations.
                original_total=js("document.getElementById('graph-total').textContent")
                js("document.querySelector('button[onclick=\"graphFit()\"]').click()")
                assert int(js("document.getElementById('graph-zoom-label').textContent.replace('%','')")) < 100
                assert js("document.querySelectorAll('#graph-minimap rect').length") == 9
                js("document.querySelector('.graph-navigation').scrollIntoView({block:'center'})")
                shot("preview-graph-fit.png")
                js("document.querySelector('button[onclick=\"graphZoomReset()\"]').click()")
                js("document.getElementById('graph-minimap').dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:document.getElementById('graph-minimap').getBoundingClientRect().x+document.getElementById('graph-minimap').getBoundingClientRect().width/2,clientY:document.getElementById('graph-minimap').getBoundingClientRect().bottom-4}))")
                assert js("document.querySelector('.graph-viewport').scrollTop")>0
                js("document.getElementById('graph-find-layer').value="+json.dumps(out)+";document.getElementById('graph-find-layer').dispatchEvent(new Event('change'))")
                assert js("document.querySelector('.graph-selected').dataset.graphNode")==out
                assert js("document.querySelector('.graph-viewport').scrollTop")>0
                js("document.getElementById('graph-find-layer').value="+json.dumps(conv)+";document.getElementById('graph-find-layer').dispatchEvent(new Event('change'))")
                assert js("document.getElementById('graph-total').textContent")==original_total

                # Move a real block using a mouse gesture; this must not change the graph fingerprint.
                js("document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+'] .graph-move-handle').scrollIntoView({block:'center'})")
                point=js("(()=>{const r=document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+'] .graph-move-handle').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
                call("Input.dispatchMouseEvent",{"type":"mousePressed","button":"left","buttons":1,**point})
                call("Input.dispatchMouseEvent",{"type":"mouseMoved","button":"left","buttons":1,"x":point["x"]+100,"y":point["y"]+30})
                call("Input.dispatchMouseEvent",{"type":"mouseReleased","button":"left","buttons":0,"x":point["x"]+100,"y":point["y"]+30})
                wait_for(lambda:js("!!document.querySelector('.graph-manual')"))
                assert js("document.getElementById('graph-valid').textContent==='Valid graph'")
                moved_x=js("parseInt(document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+']').style.left)")
                assert moved_x>100
                # At 115%, 46 on-screen pixels must mean approximately 40 layout pixels.
                js("document.querySelector('button[aria-label=\"Zoom in\"]').click()")
                assert js("document.getElementById('graph-zoom-label').textContent")=="115%"
                js("document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+'] .graph-move-handle').scrollIntoView({block:'center'})")
                point=js("(()=>{const r=document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+'] .graph-move-handle').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
                call("Input.dispatchMouseEvent",{"type":"mousePressed","button":"left","buttons":1,**point})
                call("Input.dispatchMouseEvent",{"type":"mouseMoved","button":"left","buttons":1,"x":point["x"]+46,"y":point["y"]})
                call("Input.dispatchMouseEvent",{"type":"mouseReleased","button":"left","buttons":0,"x":point["x"]+46,"y":point["y"]})
                scaled_x=js("parseInt(document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+']').style.left)")
                assert abs(scaled_x-moved_x-40)<=2,(scaled_x,moved_x)
                js("document.getElementById('graph-undo').click()")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph'"))
                assert js("parseInt(document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+']').style.left)")==moved_x
                js("document.getElementById('graph-redo').click()")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph'"))
                assert js("parseInt(document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+']').style.left)")==scaled_x
                moved_x=scaled_x
                assert js("document.getElementById('graph-zoom-label').textContent")=="115%"
                js("document.querySelector('button[onclick=\"graphZoomReset()\"]').click()")
                # Keyboard reposition is also available on the move handle.
                js("document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+'] .graph-move-handle').focus()")
                call("Input.dispatchKeyEvent",{"type":"keyDown","key":"ArrowRight","code":"ArrowRight","windowsVirtualKeyCode":39})
                call("Input.dispatchKeyEvent",{"type":"keyUp","key":"ArrowRight","code":"ArrowRight","windowsVirtualKeyCode":39})
                wait_for(lambda:js("parseInt(document.querySelector('[data-graph-node='+JSON.stringify("+json.dumps(conv)+")+']').style.left)")==moved_x+20)
                shot("preview-graph-free-layout.png")
                js("document.getElementById('graph-name').value='Custom branched graph'; document.getElementById('graph-name').dispatchEvent(new Event('input'))")
                js("document.getElementById('graph-save-top').click()")
                wait_for(lambda:js("document.querySelector('.graph-saved')?.textContent.includes('revision 1')"))
                graph_records=json.loads(get(url+"/api/graph/designs"))["designs"]
                assert len(graph_records)==1 and graph_records[0]["analysis"]["valid"] and len(graph_records[0]["graph"]["nodes"])==7
                assert graph_records[0]["analysis"]["nodes"][merge]["shape"]==[64]
                assert graph_records[0]["graph"]["layout"][conv]["x"]==moved_x+20
                assert graph_records[0]["analysis"]["total_parameters"]==32*19*9+256*(64+1)
                saved=graph_records[0]
                js("document.getElementById('graph-undo').click()")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph'"))
                assert js("document.getElementById('graph-name').value")!="Custom branched graph"
                assert json.loads(get(url+"/api/graph/designs/"+saved["id"]))==saved
                js("document.getElementById('graph-redo').click()")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph'"))
                assert js("document.getElementById('graph-name').value")=="Custom branched graph"
                js("document.getElementById('graph-save-top').click()")
                wait_for(lambda:js("document.querySelector('.graph-saved')?.textContent.includes('revision 2')"))
                records=json.loads(get(url+"/api/graph/designs"))["designs"]
                assert len(records)==2 and records[0]["graph"]["parent_id"]==saved["id"]
                assert records[0]["analysis"]["sha256"]==saved["analysis"]["sha256"]
                assert json.loads(get(url+"/api/graph/designs/"+saved["id"]))==saved
                js("document.querySelector('.graph-edit-history').scrollIntoView({block:'center'})")
                shot("preview-graph-undo.png")
                js("window.scrollTo(0,0)");qa_view("graph-studio",".graph-workspace","Studio");shot("preview-graph-custom.png")
                js("document.querySelector('.graph-workspace').scrollIntoView({block:'start'})");shot("preview-graph-canvas.png")
                # Template graph and source references: change the architecture, not execution.
                js("document.getElementById('graph-template').value='transformer';document.getElementById('graph-template').dispatchEvent(new Event('change'))")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph' && document.querySelector('.graph-templates strong').textContent.includes('Attention-based chess model')"))
                assert js("Array.from(document.querySelectorAll('.graph-card strong')).some(n=>n.textContent==='Transformer encoder')")
                assert js("document.getElementById('graph-undo').disabled && document.getElementById('graph-redo').disabled")
                js("document.getElementById('graph-save-top').click()")
                wait_for(lambda:js("document.querySelector('.graph-saved')?.textContent.includes('revision 1') && document.querySelectorAll('.graph-versions .studio-saved-card').length===3"))
                js("document.getElementById('graph-template').value='nnue';document.getElementById('graph-template').dispatchEvent(new Event('change'))")
                wait_for(lambda:js("document.getElementById('graph-valid').textContent==='Valid graph' && document.querySelector('.graph-templates strong').textContent.includes('Compact position evaluator')"))
                js("document.getElementById('graph-save-top').click()")
                wait_for(lambda:js("document.querySelectorAll('.graph-versions .studio-saved-card').length===4"))
                for w,h,mobile in ((1366,768,False),(768,1024,True),(390,844,True),(320,640,True)):
                    call("Emulation.setDeviceMetricsOverride", {"width":w,"height":h,"deviceScaleFactor":1,"mobile":mobile})
                    assert js("document.documentElement.scrollWidth<=innerWidth"),f"Graph Studio overflow at {w}"
                    if w==390:
                        js("window.scrollTo(0,0)");shot("preview-graph-mobile.png")
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                call("Emulation.setTouchEmulationEnabled", {"enabled":True,"maxTouchPoints":1})
                js("document.querySelector('button[onclick=\"graphFit()\"]').click()")
                js("document.querySelector('.graph-navigation').scrollIntoView({block:'center'})")
                shot("preview-graph-fit-mobile.png")
                js("document.querySelector('button[onclick=\"graphZoomReset()\"]').click()")
                js("document.querySelector('.graph-move-handle').scrollIntoView({block:'center'})")
                pt=js("(()=>{const r=document.querySelector('.graph-move-handle').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
                call("Input.dispatchTouchEvent", {"type":"touchStart","touchPoints":[pt]})
                call("Input.dispatchTouchEvent", {"type":"touchMove","touchPoints":[{"x":pt["x"]+30,"y":pt["y"]+50}]})
                call("Input.dispatchTouchEvent", {"type":"touchEnd","touchPoints":[]})
                wait_for(lambda:js("!!document.querySelector('.graph-manual')"))
                assert js("document.documentElement.scrollWidth<=innerWidth")
                assert js("document.getElementById('graph-valid').textContent==='Valid graph'")
                call("Emulation.setTouchEmulationEnabled", {"enabled":False})
                print("Freeform Studio: custom DAG, ports, validation, saved revisions, movable blocks via mouse/touch/keyboard and responsive layout.")
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                js("document.querySelector('button[onclick=\"goStudio()\"]').click()")
                wait_for(lambda: js("document.querySelector('.studio-valid')?.textContent==='Compatible'"))
                assert js("document.querySelectorAll('[data-studio-node]').length")==6
                assert js("document.getElementById('studio-blocks').textContent")=="10"
                js("studioTemplate(0)")
                wait_for(lambda: js("document.querySelector('.studio-valid').textContent==='Compatible' && document.getElementById('studio-blocks').textContent==='4'"))
                before=int(js("document.getElementById('studio-total').textContent.replaceAll(',','')"))
                js("document.querySelector('button[aria-label=\"Increase Residual blocks\"]').click()")
                wait_for(lambda: js("document.querySelector('.studio-valid').textContent==='Compatible' && document.getElementById('studio-blocks').textContent==='5'"))
                after=int(js("document.getElementById('studio-total').textContent.replaceAll(',','')"))
                assert after-before==18*64*64+4*64
                js("document.getElementById('studio-name').value='Smoke architecture'; document.getElementById('studio-name').dispatchEvent(new Event('input'))")
                js("document.getElementById('studio-save').click()")
                wait_for(lambda: js("document.querySelector('.studio-saved')?.textContent.includes('revision 1')"))
                assert js("document.querySelectorAll('.studio-saved-card').length")==1
                js("document.querySelector('[data-studio-node=\"policy\"]').click()")
                assert js("document.querySelector('.studio-explain h3').textContent")== "POLICY HEAD"
                js("window.scrollTo(0,0)")
                qa_view("exact-sonox",".studio-workspace","Studio")
                shot("preview-studio.png")
                js("document.querySelector('.studio-workspace').scrollIntoView({block:'start'})")
                shot("preview-studio-graph.png")
                js("document.querySelector('button[aria-label=\"Increase Residual blocks\"]').click()")
                wait_for(lambda: js("document.querySelector('.studio-valid').textContent==='Compatible' && document.getElementById('studio-blocks').textContent==='6'"))
                js("document.getElementById('studio-save').click()")
                wait_for(lambda: js("document.querySelector('.studio-saved')?.textContent.includes('revision 2')"))
                records=json.loads(get(url+"/api/studio/designs"))["designs"]
                assert len(records)==2 and records[0]["revision"]==2 and records[0]["design"]["parent_id"]==records[1]["id"]
                assert records[0]["analysis"]["sha256"]!=records[1]["analysis"]["sha256"]
                assert records[1]["design"]["blocks"]==5 and records[0]["design"]["blocks"]==6
                js("goHome()")
                wait_for(lambda: js("!!document.querySelector('.research-hero')"))
                js("goStudio()")
                wait_for(lambda: js("document.querySelectorAll('.studio-saved-card').length===2"))
                js("document.querySelectorAll('.studio-saved-card')[1].click()")
                assert js("document.getElementById('studio-blocks').textContent")== "5"
                assert js("document.querySelector('.studio-export').getAttribute('href').endsWith("+json.dumps(records[1]["id"])+")")
                for w,h,mobile in ((1440,1000,False),(1366,768,False),(768,1024,True),(390,844,True),(320,640,True)):
                    call("Emulation.setDeviceMetricsOverride", {"width":w,"height":h,"deviceScaleFactor":1,"mobile":mobile})
                    assert js("document.documentElement.scrollWidth<=innerWidth"),f"Studio overflow at {w}"
                    if w==390:
                        js("window.scrollTo(0,0)")
                        shot("preview-studio-mobile.png")
                print("Model Studio smoke: no-code graph, exact parameter delta, saved immutable revision, reopened older design, desktop/mobile.")

                # Visual training workflow and notebook round-trip, never execute training.
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                js("document.querySelector('button[onclick=\"goTraining()\"]').click()")
                wait_for(lambda:js("document.getElementById('training-valid')?.textContent==='Ready to export'"))
                assert js("document.querySelectorAll('[data-training-id]').length")==5
                # Change MCTS simulations visually and reorder the checkpoint stage.
                js("document.querySelectorAll('[data-training-id] .training-stage-main')[3].click()")
                js("document.getElementById('train-simulations').value='16';document.getElementById('train-simulations').dispatchEvent(new Event('change'))")
                wait_for(lambda:js("document.getElementById('training-valid').textContent==='Ready to export'"))
                js("document.querySelectorAll('[data-training-id]')[2].querySelector('.training-stage-controls button').click()")
                wait_for(lambda:js("document.getElementById('training-valid').textContent==='Ready to export'"))
                js("window.scrollTo(0,0)");qa_view("training-workflow",".training-shell","Training");shot("preview-training-workflow.png")
                js("document.querySelector('.training-workspace').scrollIntoView({block:'start'})");shot("preview-training-flow.png")
                downloads=Path(temp)/"downloads";downloads.mkdir()
                call("Browser.setDownloadBehavior",{"behavior":"allow","downloadPath":str(downloads)})
                js("document.getElementById('training-export').click()")
                notebook_file=wait_for(lambda:next(iter(downloads.glob("*.ipynb")),None),timeout=30)
                book=json.loads(notebook_file.read_text(encoding="utf-8"))
                spec=book["metadata"]["chesslab_training"]["workflow"]
                assert [st["kind"] for st in spec["stages"]]==["supervised","checkpoint","evaluate","selfplay","checkpoint"]
                assert spec["stages"][3]["params"]["simulations"]==16
                assert "RUN_TRAINING = False" in "".join(book["cells"][1]["source"])
                js("document.querySelector('.training-tabs button:nth-child(2)').click()")
                def import_file(path):
                    doc=call("DOM.getDocument")["root"]["nodeId"]
                    target=call("DOM.querySelector",{"nodeId":doc,"selector":"input[type=file]"})["nodeId"]
                    assert target
                    notebook_epoch=js("Number(document.querySelector('.notebook-workspace')?.dataset.importEpoch||0)") if path.suffix.lower()==".ipynb" else None
                    call("DOM.setFileInputFiles",{"nodeId":target,"files":[str(path)]})
                    if notebook_epoch is not None:
                        wait_for(lambda:js("Number(document.querySelector('.notebook-workspace')?.dataset.importEpoch||0)>"+str(notebook_epoch)))
                        assert js("document.querySelector('.notebook-workspace .graph-panel-head h2').textContent")==path.stem
                import_file(notebook_file)
                wait_for(lambda:js("document.querySelectorAll('[data-nb-index]').length>10"))
                js("document.querySelector('button[onclick=\"notebookWorkflow()\"]').click()")
                wait_for(lambda:js("document.getElementById('training-valid')?.textContent==='Ready to export'"))
                assert js("document.querySelectorAll('[data-training-id]').length")==5
                js("document.querySelector('.training-tabs button:nth-child(2)').click()")
                arbitrary=Path(temp)/"example.ipynb"
                arbitrary.write_text(json.dumps({"nbformat":4,"nbformat_minor":5,"metadata":{"custom":"preserve"},
                    "cells":[{"cell_type":"markdown","id":"one","metadata":{"tag":"keep"},"source":["# Test notebook"]},
                    {"cell_type":"code","id":"two","metadata":{"arbitrary":True},"source":["print('not executed')"],"execution_count":7,"outputs":[{"output_type":"stream","name":"stdout","text":"old result"}]},
                    {"cell_type":"raw","id":"three","metadata":{},"source":["keep raw"]}]}),encoding="utf-8")
                import_file(arbitrary)
                wait_for(lambda:js("document.querySelectorAll('[data-nb-index]').length===3"))
                js("document.querySelector('[data-nb-index=\"1\"] .training-stage-controls button').click()")
                assert js("document.querySelector('[data-nb-index=\"0\"] strong').textContent.includes('not executed')")
                js("document.querySelector('[data-nb-index=\"0\"] .training-stage-main').click()")
                js("document.getElementById('nb-source').value=\"print('edited but not executed')\";document.getElementById('nb-source').dispatchEvent(new Event('change'))")
                js("document.getElementById('notebook-download').click()")
                edited_path=wait_for(lambda:next(iter(downloads.glob("example-edited*.ipynb")),None),timeout=30)
                edited=json.loads(edited_path.read_text(encoding="utf-8"))
                assert edited["metadata"]["custom"]=="preserve"
                assert [cell["id"] for cell in edited["cells"]]==["two","one","three"]
                assert edited["cells"][0]["metadata"]["arbitrary"] and edited["cells"][0]["source"]=="print('edited but not executed')"
                assert edited["cells"][0]["execution_count"] is None and edited["cells"][0]["outputs"]==[]
                assert edited["cells"][1]["metadata"]["tag"]=="keep" and edited["cells"][2]["source"]==["keep raw"]
                qa_view("notebook-editor",".training-shell","Training")
                shot("preview-notebook-editor.png")
                for tab in (0,1):
                    js(f"document.querySelectorAll('.training-tabs button')[{tab}].click()")
                    for w,h,mobile in ((1366,768,False),(768,1024,True),(390,844,True),(320,640,True)):
                        call("Emulation.setDeviceMetricsOverride", {"width":w,"height":h,"deviceScaleFactor":1,"mobile":mobile})
                        assert js("document.documentElement.scrollWidth<=innerWidth"),f"Training UI overflow at {w}"
                        if w==390 and tab==0:
                            js("window.scrollTo(0,0)");shot("preview-training-mobile.png")
                print("Training workflow smoke: edit/reorder stages, actual portable IPYNB download, managed round-trip, arbitrary notebook cells reordered/edited/exported without execution, responsive screens.")
                # Dataset workspace uses a local file picker, real parser, and real downloaded PGNs.
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                js("goDatasets()")
                qa_view("dataset-empty",".dataset-shell","Data")
                pgn_fixture=Path(temp)/"dataset-fixture.pgn"
                games=[("e4 e5","1-0"),("d4 d5","0-1"),("c4 c5","1/2-1/2"),
                       ("Nf3 Nf6","1-0"),("b3 b6","0-1"),("g3 g6","1/2-1/2")]
                original="".join(f'[Event "Test"]\n[WhiteElo "1800"]\n[BlackElo "1900"]\n[Result "{r}"]\n\n1. {m} {r}\n\n' for m,r in games+[games[0]])
                pgn_fixture.write_text(original,encoding="utf-8")
                import_file(pgn_fixture)
                wait_for(lambda:js("!document.querySelector('#dataset-inspect').disabled"))
                js("document.querySelector('#dataset-inspect').click()")
                wait_for(lambda:js("document.querySelector('#dataset-result-title')?.textContent==='6 usable games'"))
                assert js("Array.from(document.querySelectorAll('.dataset-exclusions>div')).some(x=>x.textContent.includes('Duplicate move sequence')&&x.querySelector('b').textContent==='1')")
                assert js("Array.from(document.querySelectorAll('.dataset-detail-grid dd')).reduce((n,x)=>n+parseInt(x.textContent),0)") == 6
                assert js("document.querySelector('.dataset-results').textContent.includes('Duplicate move sequence')")
                qa_view("dataset-result",".dataset-results","Data")
                ds_downloads=Path(temp)/"dataset-downloads";ds_downloads.mkdir()
                call("Browser.setDownloadBehavior",{"behavior":"allow","downloadPath":str(ds_downloads)})
                for kind,name in (("clean","chesslab-cleaned.pgn"),("train","chesslab-train.pgn"),
                                  ("validation","chesslab-validation.pgn"),("manifest","chesslab-dataset-manifest.json")):
                    js(f"datasetExport('{kind}')")
                    wait_for(lambda:(ds_downloads/name).is_file(),timeout=20)
                import hashlib
                manifest=json.loads((ds_downloads/"chesslab-dataset-manifest.json").read_text(encoding="utf-8"))
                assert manifest["eligible"]==6 and "exports" not in manifest
                assert hashlib.sha256((ds_downloads/"chesslab-cleaned.pgn").read_bytes()).hexdigest()==manifest["clean_sha256"]
                assert pgn_fixture.read_text(encoding="utf-8")==original
                # Explicit data-to-training handoff: actual download, review before changing the draft.
                linked_downloads=Path(temp)/"linked-downloads";linked_downloads.mkdir()
                call("Browser.setDownloadBehavior",{"behavior":"allow","downloadPath":str(linked_downloads)})
                js("document.getElementById('dataset-link').click()")
                wait_for(lambda:js("document.querySelector('.training-dataset-transfer')&&!document.querySelector('#training-dataset-apply').disabled"))
                assert js("document.querySelectorAll('.dataset-linked-chip').length")==0
                assert js("document.querySelectorAll('[data-training-id]').length")==5
                wait_for(lambda:(linked_downloads/"chesslab-cleaned.pgn").is_file(),timeout=20)
                assert hashlib.sha256((linked_downloads/"chesslab-cleaned.pgn").read_bytes()).hexdigest()==manifest["clean_sha256"]
                assert js("document.activeElement.id")== "training-dataset-review"
                qa_view("training-dataset-review",".training-dataset-transfer","Training")
                js("document.querySelector('#training-dataset-apply').click()")
                wait_for(lambda:js("document.getElementById('training-valid')?.textContent==='Ready to export'"))
                assert js("document.querySelectorAll('[data-training-id]').length")==5
                assert js("document.querySelector('#training-dataset-bound')?.textContent.includes('dataset-fixture.pgn')")
                assert js("document.querySelector('#train-pgn_path').value")=="chesslab-cleaned.pgn"
                assert js("document.querySelector('#train-validation_percent').value")=="20"
                assert js("document.querySelector('#train-max_positions').value")=="12"
                assert js("document.activeElement.id")== "training-dataset-bound"
                js("document.getElementById('training-dataset-bound').scrollIntoView({block:'start'})");shot("preview-training-bound.png")
                qa_view("training-dataset-linked",".training-shell","Training")
                js("document.querySelector('#train-validation_percent').value='30';document.querySelector('#train-validation_percent').dispatchEvent(new Event('change'))")
                wait_for(lambda:js("document.getElementById('training-valid')?.textContent==='Resolve settings'"))
                assert js("document.querySelector('#training-export').disabled")
                js("document.querySelector('#training-dataset-bound button').click()")
                wait_for(lambda:js("document.getElementById('training-valid')?.textContent==='Ready to export'"))
                js("document.querySelector('#training-export').click()")
                linked_notebook=wait_for(lambda:next(iter(linked_downloads.glob("*.ipynb")),None),timeout=30)
                linked_book=json.loads(linked_notebook.read_text(encoding="utf-8"))
                bound_workflow=linked_book["metadata"]["chesslab_training"]["workflow"]
                bound_stage=next(st for st in bound_workflow["stages"] if st["kind"]=="supervised")
                assert bound_stage["dataset_binding"]["cleaned_sha256"]==manifest["clean_sha256"]
                assert bound_stage["dataset_binding"]["split_seed"]==manifest["settings"]["seed"]
                assert len(bound_workflow["stages"])==len(spec["stages"])
                assert bound_workflow["architecture"]==spec["architecture"] and bound_workflow["seed"]==spec["seed"]
                assert "RUN_TRAINING = False" in "".join(linked_book["cells"][1]["source"])
                js("document.querySelector('.training-tabs button:nth-child(2)').click()")
                import_file(linked_notebook)
                wait_for(lambda:js("document.querySelectorAll('[data-nb-index]').length>10"))
                js("document.querySelector('button[onclick=\"notebookWorkflow()\"]').click()")
                wait_for(lambda:js("document.querySelectorAll('.dataset-linked-chip').length===1"))
                js("document.querySelector('.dataset-linked-chip').closest('button').click()")
                wait_for(lambda:js("!!document.querySelector('#training-dataset-bound')"))
                js("document.querySelector('#training-dataset-bound button:nth-of-type(2)').click()")
                wait_for(lambda:js("!document.querySelector('.dataset-linked-chip')"))
                # Cancelled handoff is non-mutating, and a self-play-only flow can add a stage explicitly.
                js("document.querySelector('#training-preset').value='zero';document.querySelector('#training-preset').dispatchEvent(new Event('change'))")
                wait_for(lambda:js("document.querySelectorAll('[data-training-id]').length===2"))
                js("goDatasets()");js("document.getElementById('dataset-link').click()")
                wait_for(lambda:js("document.querySelector('.training-dataset-transfer')&&!document.querySelector('#training-dataset-apply').disabled"))
                assert js("document.querySelector('#training-dataset-target').value")=="new"
                js("trainingDatasetCancel()")
                assert js("document.querySelectorAll('[data-training-id]').length")==2
                js("goDatasets()");js("document.getElementById('dataset-link').click()")
                wait_for(lambda:js("document.querySelector('.training-dataset-transfer')&&!document.querySelector('#training-dataset-apply').disabled"))
                js("document.querySelector('#training-dataset-apply').click()")
                wait_for(lambda:js("document.getElementById('training-valid')?.textContent==='Ready to export'"))
                assert js("document.querySelectorAll('[data-training-id]').length")==3
                assert js("document.querySelector('[data-training-id] .dataset-linked-chip')!==null")
                js("goDatasets()")
                print("Dataset link smoke: actual download, review/accept/cancel, existing/new stage, exact notebook metadata, mismatch/restore, reimport/unlink; training disabled.")
                js("datasetField('min_rating',2500)")
                assert js("!document.querySelector('#dataset-clean')")
                js("document.querySelector('#dataset-inspect').click()")
                wait_for(lambda:js("document.querySelector('#dataset-result-title')?.textContent==='0 usable games'"))
                assert js("Array.from(document.querySelectorAll('.dataset-exclusions>div')).some(x=>x.textContent.includes('Outside the selected rating range')&&x.querySelector('b').textContent==='7')")
                qa_view("dataset-no-results",".dataset-results","Data")
                malformed=Path(temp)/"malformed.pgn";malformed.write_bytes(b"\xff")
                import_file(malformed);js("document.querySelector('#dataset-inspect').click()")
                wait_for(lambda:js("document.querySelector('.dataset-controls [role=alert]')?.textContent.includes('UTF-8')"))
                qa_view("dataset-error",".dataset-controls","Data")
                print("Dataset workspace smoke: local PGN import, real exclusions, four downloads, source unchanged, filter invalidation, empty/error states and responsive design.")
                # Public remote source: actual API in live mode, controlled rows in routine regression.
                js("datasetModeChange('hub')")
                js("document.querySelector('input[onchange*=\"min_rating\"]').value='0';document.querySelector('input[onchange*=\"min_rating\"]').dispatchEvent(new Event('change'))")
                js("document.querySelector('.hub-mapping summary').click()")
                assert js("document.querySelector('#hub-layout').getBoundingClientRect().height>0")
                js("document.querySelector('.hub-mapping summary').click()")
                qa_view("hub-source-empty",".hub-source-fields","Data")
                js("document.querySelector('#hub-inspect').click()")
                wait_for(lambda:js("!!document.querySelector('#dataset-result-title')"),timeout=35)
                retained=int(js("document.querySelector('.dataset-metrics article:nth-child(2) strong').textContent"))
                assert retained>0 and (live_hub or retained==6)
                assert js("document.querySelector('.dataset-results').textContent.includes('Public API preview only')")
                qa_view("hub-source-preview",".dataset-results","Data")
                js("hubField('revision','abc123');document.querySelector('#hub-inspect').click()")
                wait_for(lambda:js("document.querySelector('.dataset-controls [role=alert]')?.textContent.includes('published default')"))
                qa_view("hub-source-error",".dataset-controls","Data")
                js("hubField('revision','main')")
                js("document.querySelector('#hub-link').click()")
                wait_for(lambda:js("document.querySelector('#training-hub-review')&&!document.querySelector('#training-hub-apply').disabled"))
                assert js("document.activeElement.id")=="training-hub-review"
                prior_count=js("document.querySelectorAll('[data-training-id]').length")
                qa_view("training-hub-review",".training-dataset-transfer","Training")
                js("document.querySelector('#training-hub-apply').click()")
                wait_for(lambda:js("document.getElementById('training-valid')?.textContent==='Ready to export'"))
                assert js("document.querySelector('#training-hub-bound')?.textContent.includes('Lichess/standard-chess-games')")
                assert js("document.querySelectorAll('[data-training-id]').length")==prior_count
                assert js("!document.querySelector('#train-pgn_path')")
                assert js("document.activeElement.id")=="training-hub-bound"
                qa_view("training-hub-linked",".training-shell","Training")
                shot("preview-hub-linked.png")
                hub_downloads=Path(temp)/"hub-downloads";hub_downloads.mkdir()
                call("Browser.setDownloadBehavior",{"behavior":"allow","downloadPath":str(hub_downloads)})
                js("document.querySelector('#training-export').click()")
                hub_notebook=wait_for(lambda:next(iter(hub_downloads.glob("*.ipynb")),None),timeout=30)
                hub_book=json.loads(hub_notebook.read_text(encoding="utf-8"))
                hub_st=next(st for st in hub_book["metadata"]["chesslab_training"]["workflow"]["stages"] if st["kind"]=="supervised")
                assert hub_st["hub_source"]["repo"]=="Lichess/standard-chess-games" and not hub_st.get("dataset_binding")
                assert hub_st["hub_source"]["max_rows"]==10000
                assert "RUN_TRAINING = False" in "".join(hub_book["cells"][1]["source"])
                assert any('"streaming":True' in "".join(cell["source"]) for cell in hub_book["cells"])
                js("document.querySelector('.training-tabs button:nth-child(2)').click()");import_file(hub_notebook)
                wait_for(lambda:js("document.querySelectorAll('[data-nb-index]').length>10"))
                js("document.querySelector('button[onclick=\"notebookWorkflow()\"]').click()")
                wait_for(lambda:js("document.querySelector('.dataset-linked-chip')?.textContent.includes('stream')"))
                js("document.querySelector('.dataset-linked-chip').closest('button').click()")
                wait_for(lambda:js("!!document.querySelector('#training-hub-bound')"))
                js("document.querySelector('#training-hub-bound button:nth-of-type(2)').click()")
                wait_for(lambda:js("!!document.querySelector('#train-pgn_path')"))
                print("Hub source smoke:", "live public API" if live_hub else "controlled API rows", retained,"retained games, real UI preview, pinned-revision feedback, stream link, notebook export/import and unlink. No streaming training.")
                # Direct archive source review, no arbitrary URL fetch by the web app.
                js("goDatasets();datasetModeChange('archive')")
                qa_view("archive-source-empty",".archive-explainer","Data")
                js("document.querySelector('#archive-url').value='http://127.0.0.1/file.zip';document.querySelector('#archive-url').dispatchEvent(new Event('change'))")
                js("document.querySelector('#archive-link').click()")
                wait_for(lambda:js("document.querySelector('.dataset-controls [role=alert]')?.textContent.includes('public HTTPS')"))
                qa_view("archive-source-error",".dataset-controls","Data")
                source_url="https://database.lichess.org/broadcast/lichess_db_broadcast_2026-11.pgn.zip"
                js("document.querySelector('#archive-url').value="+json.dumps(source_url)+";document.querySelector('#archive-url').dispatchEvent(new Event('change'))")
                assert js("document.querySelector('#archive-format').value")=="zip"
                assert js("document.querySelector('.dataset-controls').textContent.includes('byte-range')")
                assert not js("document.querySelector('#archive-preview').disabled")
                js("document.querySelector('#archive-preview').click()")
                wait_for(lambda:js("!!document.querySelector('#dataset-result-title')"),timeout=50)
                archive_retained=int(js("document.querySelector('.dataset-metrics article:nth-child(2) strong').textContent"))
                assert archive_retained>0 and (live_archive or archive_retained==6)
                assert js("document.querySelector('.dataset-results').textContent.includes('Official Lichess archive sample only')")
                qa_view("archive-source-preview",".dataset-results","Data")
                ap_downloads=Path(temp)/"archive-preview-downloads";ap_downloads.mkdir()
                call("Browser.setDownloadBehavior",{"behavior":"allow","downloadPath":str(ap_downloads)})
                js("datasetExport('manifest');datasetExport('clean')")
                wait_for(lambda:(ap_downloads/"chesslab-dataset-manifest.json").is_file() and (ap_downloads/"chesslab-cleaned.pgn").is_file(),timeout=20)
                ap_manifest=json.loads((ap_downloads/"chesslab-dataset-manifest.json").read_text(encoding="utf-8"))
                assert ap_manifest["source"]["remote_archive_preview"] and ap_manifest["source"]["archive_url"]==source_url
                assert ap_manifest["source"]["file_bytes"] is None
                assert hashlib.sha256((ap_downloads/"chesslab-cleaned.pgn").read_bytes()).hexdigest()==ap_manifest["clean_sha256"]
                js("datasetField('min_rating',4000)")
                assert js("!document.querySelector('#dataset-clean')")
                js("datasetField('min_rating',0)")
                print("Official archive preview smoke:", "live Lichess archive" if live_archive else "bounded fixture",archive_retained,"retained games, actual cleaned file and report download.")
                js("archiveField('network_mib',2);archiveField('expanded_mib',2)")
                js("document.querySelector('#archive-link').click()")
                wait_for(lambda:js("document.querySelector('#training-archive-review')&&!document.querySelector('#training-archive-apply').disabled"))
                assert js("document.activeElement.id")=="training-archive-review"
                prior_count=js("document.querySelectorAll('[data-training-id]').length")
                qa_view("training-archive-review",".training-dataset-transfer","Training")
                js("document.querySelector('#training-archive-apply').click()")
                wait_for(lambda:js("document.getElementById('training-valid')?.textContent==='Ready to export'"))
                assert js("document.querySelector('#training-archive-bound')?.textContent.includes('lichess_db_broadcast_2026-11.pgn.zip')")
                assert js("document.querySelectorAll('[data-training-id]').length")==prior_count
                assert js("!document.querySelector('#train-pgn_path')")
                assert js("document.activeElement.id")=="training-archive-bound"
                qa_view("training-archive-linked",".training-shell","Training")
                shot("preview-archive-link.png")
                arc_downloads=Path(temp)/"archive-notebooks";arc_downloads.mkdir()
                call("Browser.setDownloadBehavior",{"behavior":"allow","downloadPath":str(arc_downloads)})
                js("document.querySelector('#training-export').click()")
                arc_nb=wait_for(lambda:next(iter(arc_downloads.glob("*.ipynb")),None),timeout=30)
                arc_book=json.loads(arc_nb.read_text(encoding="utf-8"))
                arc_st=next(st for st in arc_book["metadata"]["chesslab_training"]["workflow"]["stages"] if st["kind"]=="supervised")
                assert arc_st["archive_source"]["url"]==source_url and arc_st["archive_source"]["format"]=="zip"
                assert arc_st["archive_source"]["network_mib"]==2 and not arc_st.get("hub_source") and not arc_st.get("dataset_binding")
                assert "RUN_TRAINING = False" in "".join(arc_book["cells"][1]["source"])
                assert "CHECK_REMOTE_DATA = False" in "".join(arc_book["cells"][1]["source"])
                assert any("probe_remote_sources(CONFIG)" in "".join(cell["source"]) for cell in arc_book["cells"])
                js("document.querySelector('.training-tabs button:nth-child(2)').click()");import_file(arc_nb)
                wait_for(lambda:js("document.querySelectorAll('[data-nb-index]').length>10"))
                js("document.querySelector('button[onclick=\"notebookWorkflow()\"]').click()")
                wait_for(lambda:js("document.querySelector('.dataset-linked-chip')?.textContent.includes('Direct file')"))
                js("document.querySelector('.dataset-linked-chip').closest('button').click()")
                wait_for(lambda:js("!!document.querySelector('#training-archive-bound')"))
                js("document.querySelector('#training-archive-bound button:nth-of-type(2)').click()")
                wait_for(lambda:js("!!document.querySelector('#train-pgn_path')"))
                print("Archive source smoke: direct URL validation, detected ZIP format, bounded configuration, review/link, notebook probe defaults, export/import and unlink. Link validation fetched no arbitrary remote file; training disabled.")
                # The new dashboard reads only actual isolated experiment records.
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                js("goHome()")
                wait_for(lambda:js("document.getElementById('dashboard-stamp')?.textContent.startsWith('Updated')"))
                benchmark_summary=run["summary"]
                expected_bench_text=("No scored outcomes" if not benchmark_summary["completed"] else f"A score {benchmark_summary['a_score']*100:.1f}% on scored outcomes")
                assert js("document.querySelector('.dash-benchmark').textContent.includes("+json.dumps(expected_bench_text)+")"),"Dashboard must match actual scored games"
                assert js("document.querySelector('.dash-benchmark').textContent.includes("+json.dumps("Excluded "+str(benchmark_summary["truncated"]+benchmark_summary["errors"]+benchmark_summary["cancelled"]))+")")
                assert js("document.querySelector('.dash-diagnostic').textContent.includes('Avoid immediate checkmate')")
                assert js("document.querySelector('.dash-diagnostic').textContent.includes("+json.dumps(str(result["summary"]["a"]["solved"])+" / 6")+")")
                assert js("document.querySelector('.dash-designs').textContent.includes('Revision')")
                assert js("document.querySelectorAll('.dash-history-row').length")>=1
                assert js("document.querySelectorAll('.heat-cell').length") == 28
                assert js("document.querySelectorAll('.heat-cell:not(.heat-empty)').length") >= 1
                js("window.scrollTo(0,0)");shot("preview-dashboard-real.png")
                js("document.querySelector('.dashboard-insights').scrollIntoView({block:'start'})");shot("preview-dashboard-insights.png")
                # Confirm semantic nav highlight and reduced-motion graph trace.
                assert js("document.querySelector('[aria-current=page]').textContent")== "Overview"
                js("goGraph()")
                wait_for(lambda:js("document.getElementById('graph-valid')?.textContent!=='Checking…' && document.querySelectorAll('[data-graph-node]').length>1"))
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
                (output/"release-qa.json").write_text(json.dumps({"version":expected_version,"screens":qa_results,"runtime_errors":runtime_errors},indent=2),encoding="utf-8")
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
