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

                js("goCatalog()")
                wait_for(lambda:js("document.querySelectorAll('.model-card').length===1"))
                qa_view("public-models",".model-card","Models")
                assert not js("document.querySelector('.model-card').innerText.includes('Unavailable')")
                js("document.querySelector('.model-card button').click()")
                wait_for(lambda:js("!!document.getElementById('engA')"))
                assert js("document.getElementById('engA').options.length===1")
                assert js("document.getElementById('engB').options.length===1")
                qa_view("public-compare",".comparison-setup","Compare")
                js("goHome()");wait_for(lambda:js("!!document.querySelector('.research-hero')"))
                js("openSetup('pass_and_play');setForm('autoRotate',false);setForm('eval',false);startGame()")
                wait_for(lambda:js("!!document.querySelector('.play-board')"))
                qa_view("public-play",".play-board")
                for square in [12,28]:
                    pos=js("(()=>{const r=document.querySelector('[data-sq="+chr(34)+str(square)+chr(34)+"]').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
                    call("Input.dispatchMouseEvent",{"type":"mousePressed","button":"left","buttons":1,"clickCount":1,**pos})
                    call("Input.dispatchMouseEvent",{"type":"mouseReleased","button":"left","buttons":0,"clickCount":1,**pos})
                wait_for(lambda:js("document.querySelector('.game-status').textContent.includes('e2 to e4')"))
                assert js("document.querySelectorAll('.play-board .last').length") == 2
                js("goHome()");wait_for(lambda:js("!!document.querySelector('.research-hero')"))
                client=httpx.Client(base_url=url,timeout=20)
                def post(path,payload):
                    r=client.post(path,json=payload);r.raise_for_status();return r.json()
                req={"engine_a":{"id":"stockfish","level":0},"engine_b":{"id":"stockfish","level":0},"games":2,"max_plies":20}
                js("goBenchmarks()")
                wait_for(lambda:js("!!document.getElementById('benchGames')"))
                assert js("document.getElementById('benchGames').options.length===1")
                assert js("Array.from(document.getElementById('benchPlies').options).every(o=>Number(o.value)<=40)")
                qa_view("public-benchmark",".benchmark-config","Benchmarks")
                run=post("/api/benchmarks",req)
                def finished():
                    data=client.get("/api/benchmarks/"+run["id"]).json()
                    return data if data["status"] not in ("queued","running") else None
                run=wait_for(finished,timeout=100)
                assert run["status"]=="completed" and len(run["games"])==2 and run["summary"]["errors"]==0,run
                assert {g["a_color"] for g in run["games"]}=={"white","black"}
                for g in run["games"]:
                    replay=client.get("/api/benchmarks/"+run["id"]+"/games/"+str(g["game"])+"/replay")
                    assert replay.status_code==200 and replay.json()["frames"]
                js("goDiagnostics()");wait_for(lambda:js("!!document.querySelector('.diag-suite')"))
                qa_view("public-diagnostics",".diag-suite","Diagnostics")
                dr=post("/api/diagnostics",{"engine_a":req["engine_a"],"engine_b":req["engine_b"],"suite":"mate-in-one-v1"})
                def diag_done():
                    data=client.get("/api/diagnostics/"+dr["id"]).json()
                    return data if data["status"] not in ("queued","running") else None
                dr=wait_for(diag_done,timeout=85)
                assert dr["status"]=="completed" and all(dr["summary"][side]["tested"]==8 and dr["summary"][side]["illegal"]==dr["summary"][side]["error"]==0 for side in ("a","b")),dr
                print("Public real play, paired benchmark, recorded replay and 8-position diagnostics passed.")
                js("goGraph()");wait_for(lambda:js("!!document.querySelector('.graph-workspace')"))
                qa_view("public-studio",".graph-workspace","Studio")
                graph=next(t["graph"] for t in client.get("/api/graph/catalog").json()["templates"] if t["graph"]["nodes"] and post("/api/graph/validate",t["graph"])["valid"])
                assert post("/api/graph/validate",graph)["valid"]
                saved=post("/api/graph/designs",graph)
                assert client.get("/api/graph/designs/"+saved["id"]).status_code==200
                js("goTraining()");wait_for(lambda:js("!!document.querySelector('.training-shell')"))
                qa_view("public-training",".training-shell","Training")
                catalog=client.get("/api/training/catalog").json()
                assert catalog["presets"] and catalog["stages"]
                js("goDatasets()");wait_for(lambda:js("!!document.querySelector('.dataset-shell')"))
                qa_view("public-data",".dataset-shell","Data")
                sample=b'[Event "QA"]\n[Result "1-0"]\n\n1. e4 e5 1-0\n\n'
                report=post("/api/datasets/inspect",{"filename":"qa.pgn","sample":base64.b64encode(sample).decode(),"source_bytes":len(sample)})
                assert report
                assert client.post("/api/datasets/inspect",content=b"x"*(1024*1024+1)).status_code==413
                assert client.post("/api/datasets/archive-preview",json={"url":"https://example.com/private.zip","format":"zip"}).status_code==422
                assert not runtime_errors,runtime_errors
                print("Public 5.0 browser QA:",len(qa_results),"screen/width checks; Studio save, training catalog, PGN, and public guards passed.")
                (output/"public-release-qa.json").write_text(json.dumps({"version":expected_version,"screens":qa_results,"runtime_errors":runtime_errors},indent=2),encoding="utf-8")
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
