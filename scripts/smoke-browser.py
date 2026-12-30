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
                    return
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
                print("Browser smoke passed: model catalog, two checkpoint selection, desktop/mobile layout. No engines launched.")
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
