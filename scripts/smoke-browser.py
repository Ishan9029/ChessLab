"""Local headless browser smoke test; uses no real games or GPU inference."""
import base64
import json
import os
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
    env.update(PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1",
               CHESSLAB_ENGINE_DIR=env.get("CHESSLAB_ENGINE_DIR", str(ORIGINAL / "engines")),
               CHESSLAB_MODEL_DIR=env.get("CHESSLAB_MODEL_DIR", str(ORIGINAL / "model")), CUDA_VISIBLE_DEVICES="-1")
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
        server = subprocess.Popen([sys.executable, "-B", "-m", "uvicorn", "server.main:app",
                                   "--host", "127.0.0.1", "--port", str(port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, creationflags=flags)
        browser = None
        try:
            wait_for(lambda: json.loads(get(url + "/api/health"))["ok"])
            registry = json.loads(get(url + "/api/engines"))["engines"]
            public = bool(json.loads(get(url + "/api/health"))["publicDemo"])
            models = next(e["models"] for e in registry if e["id"] == "alphazero")
            if not public:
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
                def call(method, params=None):
                    nonlocal seq
                    seq += 1
                    ws.send(json.dumps({"id": seq, "method": method, "params": params or {}}))
                    while True:
                        event = json.loads(ws.recv(timeout=15))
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
                wait_for(lambda: js("!!document.querySelector('.research-hero')"))
                shot("preview-home.png")
                js("document.querySelector('button[onclick=\"goCatalog()\"]').click()")
                wait_for(lambda: js("document.querySelectorAll('.model-card').length>0"))
                print("Model library cards:", js("document.querySelectorAll('.model-card').length"))
                shot("preview-models.png")
                if public:
                    expected = len([e for e in registry if e["available"]])
                    assert js("document.querySelectorAll('.model-card').length") == expected
                    assert not js("document.body.innerText.includes('Unavailable')")
                    js("document.querySelector('.model-card button').click()")
                    wait_for(lambda: js("!!document.getElementById('engA')"))
                    assert js("document.getElementById('engA').options.length") == expected
                    assert js("document.getElementById('engB').options.length") == expected
                    call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                    assert js("document.documentElement.scrollWidth <= innerWidth")
                    js("goHome()")
                    wait_for(lambda: js("!!document.querySelector('.research-hero')"))
                    assert js("document.documentElement.scrollWidth <= innerWidth")
                    assert not js("document.querySelector('.metric-grid').innerText.includes('/ 0')")
                    print("Public browser smoke passed: available-only catalog, comparison and mobile; no fixed game count.")
                else:
                    js("Array.from(document.querySelectorAll('.model-card')).find(c=>c.querySelector('h2').textContent===" + json.dumps(models[0]) + ").querySelector('button').click()")
                    wait_for(lambda: js("!!document.getElementById('modelA')"))
                    assert js("document.getElementById('modelA').value") == models[0]
                    js("document.getElementById('engB').value='alphazero'; document.getElementById('engB').dispatchEvent(new Event('change'))")
                    js("document.getElementById('modelB').value=" + json.dumps(models[1]) + "; document.getElementById('modelB').dispatchEvent(new Event('change'))")
                    assert js("document.getElementById('modelA').value") == models[0]
                    assert js("document.getElementById('modelB').value") == models[1]
                    shot("preview-compare.png")
                    call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                    assert js("document.documentElement.scrollWidth <= innerWidth")
                    shot("preview-compare-mobile.png")
                    js("goHome()")
                    wait_for(lambda: js("!!document.querySelector('.research-hero')"))
                    assert js("document.documentElement.scrollWidth <= innerWidth")
                    shot("preview-mobile.png")
                    print("Browser smoke passed: model catalog, two checkpoint selection, desktop/mobile layout.")
                call("Emulation.setDeviceMetricsOverride", {"width":1440,"height":1000,"deviceScaleFactor":1,"mobile":False})
                js("document.querySelector('button[onclick=\"goBenchmarks()\"]').click()")
                wait_for(lambda: js("!!document.getElementById('benchEngA')"))
                for side in ("A","B"):
                    js(f"document.getElementById('benchEng{side}').value='stockfish'; document.getElementById('benchEng{side}').dispatchEvent(new Event('change'))")
                    js(f"document.getElementById('benchLevel{side}').value='0'; document.getElementById('benchLevel{side}').dispatchEvent(new Event('change'))")
                js("document.getElementById('benchPlies').value='40'; document.getElementById('benchPlies').dispatchEvent(new Event('change'))")
                shot("preview-benchmarks.png")
                js("document.querySelector('button[onclick=\"startBenchmark()\"]').click()")
                def finished():
                    runs=json.loads(get(url+"/api/benchmarks"))["runs"]
                    if not runs or runs[0]["status"] in ("queued","running"): return None
                    return json.loads(get(url+"/api/benchmarks/"+runs[0]["id"]))
                run=wait_for(finished,timeout=75)
                assert run["status"]=="completed", run
                assert len(run["games"])==2
                assert [g["a_color"] for g in run["games"]]==["white","black"]
                assert not run["summary"]["errors"]
                assert sum(run["summary"][k] for k in ("a_wins","b_wins","draws","truncated"))==2
                assert run["engine_a"]["artifact"]["sha256"]==run["engine_b"]["artifact"]["sha256"]
                wait_for(lambda: js("!!document.querySelector('.benchmark-metrics') && document.querySelector('.benchmark-result h2').textContent.indexOf('2 / 2')>=0"))
                shot("preview-benchmark-results.png")
                print("CPU-only benchmark smoke: two Stockfish games, colors balanced, truthful outcomes:", run["summary"])
                js("document.querySelector('button[onclick=\"goDiagnostics()\"]').click()")
                wait_for(lambda: js("!!document.querySelector('.diag-suite')"))
                for side in ("A","B"):
                    js(f"document.getElementById('benchEng{side}').value='stockfish'; document.getElementById('benchEng{side}').dispatchEvent(new Event('change'))")
                    js(f"document.getElementById('benchLevel{side}').value='0'; document.getElementById('benchLevel{side}').dispatchEvent(new Event('change'))")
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
                shot("preview-diagnostic-results.png")
                js("document.querySelector(\".diag-evidence\").scrollIntoView({block:\"center\"})")
                shot("preview-diagnostic-replay.png")
                call("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
                assert js("document.documentElement.scrollWidth <= innerWidth")
                shot("preview-diagnostic-mobile.png")
                print("CPU-only diagnostic smoke: 8 positions per engine, verified replay, desktop/mobile:",result["summary"])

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
