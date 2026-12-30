"""Local version lab. Only trusted immutable local version tags, independent test data."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
TAG = re.compile(r"v(\d+)\.(\d+)$")
NO_WINDOW = getattr(subprocess,"CREATE_NO_WINDOW",0)


class LabError(Exception):
    pass


class ReleaseNotFound(LabError):
    pass


def get_json(url, timeout=2):
    with urlopen(url,timeout=timeout) as response:
        return json.load(response)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


@dataclass
class Instance:
    version: str
    commit: str
    port: int
    process: subprocess.Popen

    @property
    def url(self):
        return "http://127.0.0.1:"+str(self.port)


class VersionLab:
    def __init__(self,repo=ROOT,workspace=None):
        self.repo=Path(repo).resolve()
        self.original=Path(os.environ.get("CHESSLAB_ASSET_ROOT", str(self.repo.parent/"chesslab"))).resolve()
        self.workspace=(Path(workspace) if workspace else self.repo.parent/"chesslab-version-tests").resolve()
        legacy_python=self.original/"venv"/"Scripts"/"python.exe"
        self.python=Path(os.environ.get("CHESSLAB_PYTHON",str(legacy_python if legacy_python.is_file() else Path(sys.executable))))
        if not self.python.is_file():
            raise LabError("Original ChessLab virtual environment not found; no installation attempted.")
        if self.workspace == self.repo or self.workspace == self.original or self.repo in self.workspace.parents or self.original in self.workspace.parents:
            raise LabError("Version workspace must be separate from both app checkouts.")
        self.current=None
        self.lock=threading.RLock()

    def git(self,*args):
        result=subprocess.run(["git",*args],cwd=self.repo,text=True,encoding="utf-8",errors="replace",
                              capture_output=True,creationflags=NO_WINDOW)
        if result.returncode:
            raise LabError("Git could not prepare release: "+result.stderr.strip()[:300])
        return result.stdout.strip()

    def versions(self):
        rows=[]
        for line in self.git("tag","-n","--list","v*").splitlines():
            parts=line.split(maxsplit=1)
            if not parts:continue
            name=parts[0]
            match=TAG.fullmatch(name)
            if match:
                rows.append({"version":name,"summary":parts[1] if len(parts)>1 else "Local release",
                             "commit":self.git("rev-parse",name+"^{commit}"),"sort":tuple(map(int,match.groups()))})
        return sorted(rows,key=lambda r:r["sort"],reverse=True)

    def release_notes(self, name):
        """Read documentation and immutable tag metadata; never launch a release."""
        if not TAG.fullmatch(name):
            raise ReleaseNotFound("Unknown release")
        rows = self.versions()
        index = next((i for i, row in enumerate(rows) if row["version"] == name), None)
        if index is None:
            raise ReleaseNotFound("Unknown release")
        row = rows[index]
        previous = rows[index + 1] if index + 1 < len(rows) else None

        def read_doc(relative):
            try:
                return (self.repo / relative).read_text(encoding="utf-8")
            except (FileNotFoundError, OSError):
                return ""

        def plain(value):
            # The API provides text, never executable markup or rendered HTML.
            value = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", value)
            return value.replace("**", "").replace("`", "").strip()

        number = name[1:]
        journal = read_doc("docs/DEVELOPMENT_JOURNAL.md")
        headings = list(re.finditer(r"^##[ \t]+(.+)$", journal, re.M))
        sections = []
        title = row["summary"]
        for i, heading in enumerate(headings):
            if not re.match(r"(?:\d+\.\s+)?Version\s+" + re.escape(number) + r"(?![\d.])", heading.group(1)):
                continue
            title = plain(heading.group(1))
            body = journal[heading.end():headings[i+1].start() if i+1 < len(headings) else len(journal)]
            for line in body.splitlines():
                line = line.strip()
                if not line:
                    continue
                label = re.match(r"\*\*([^*]+):\*\*\s*(.*)", line)
                if label:
                    sections.append({"title": label.group(1), "text": plain(label.group(2))})
                elif sections:
                    sections[-1]["text"] += "\n" + plain(line)
                else:
                    sections.append({"title": "Notes", "text": plain(line)})
            break
        changelog = read_doc("CHANGELOG.md")
        changelog_summary = next((plain(m.group(1)) for m in re.finditer(
            r"^\|\s*" + re.escape(number) + r"\s*\|[^|]*\|([^|]+)\|", changelog, re.M)), "")
        if previous:
            diff = self.git("diff", "--stat", "--no-color", previous["commit"], row["commit"])
            commits = self.git("log", "--oneline", "--no-color", previous["commit"] + ".." + row["commit"])
        else:
            diff = ""
            commits = ""
        def public(item):
            return {k: v for k, v in item.items() if k != "sort"} if item else None

        return {"release": public(row), "previous": public(previous), "title": title,
                "changelog": changelog_summary, "sections": sections,
                "diff": diff[:20000], "commits": commits[:15000],
                "documented": bool(sections)}

    def status(self):
        with self.lock:
            active=self.current
            if active and active.process.poll() is not None:
                self.current=None
                active=None
            return {"versions":[{k:v for k,v in x.items() if k!="sort"} for x in self.versions()],
                    "active":({"version":active.version,"url":active.url,"commit":active.commit} if active else None),
                    "cpu_only":True}

    def prepare(self,row):
        releases=self.workspace/"releases"
        releases.mkdir(parents=True,exist_ok=True)
        path=releases/row["version"]
        if path.exists():
            actual=subprocess.run(["git","-C",str(path),"rev-parse","HEAD"],capture_output=True,text=True,creationflags=NO_WINDOW)
            dirty=subprocess.run(["git","-C",str(path),"status","--porcelain"],capture_output=True,text=True,creationflags=NO_WINDOW)
            if actual.returncode or dirty.returncode or actual.stdout.strip()!=row["commit"] or dirty.stdout.strip():
                raise LabError("Existing test worktree has changed. Refusing to overwrite it.")
        else:
            self.git("worktree","add","--detach",str(path),row["commit"])
        return path

    def busy(self,instance):
        if instance.process.poll() is not None:
            return False
        health=get_json(instance.url+"/api/health")
        if health.get("liveGames",0):
            return True
        for route in ("/api/benchmarks","/api/diagnostics"):
            try:
                if get_json(instance.url+route).get("active"):return True
            except HTTPError as exc:
                if exc.code!=404:raise
        return False

    def stop(self,instance):
        if instance is None or instance.process.poll() is not None:return
        if os.name=="nt":
            # The PID is the exact Popen child owned by this lab, not a process
            # discovered by name/port. /T also stops venv's interpreter child.
            subprocess.run(["taskkill","/PID",str(instance.process.pid),"/T","/F"],capture_output=True,creationflags=NO_WINDOW)
        else:
            instance.process.terminate()
        try:instance.process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            instance.process.kill()
            instance.process.wait(timeout=8)

    def select(self,name):
        with self.lock:
            row=next((r for r in self.versions() if r["version"]==name),None)
            if row is None:raise LabError("Unknown or untagged version.")
            previous=self.current
            if previous and previous.process.poll() is None:
                if previous.version==name:
                    try:
                        if get_json(previous.url+"/api/health").get("ok"):return self.status()
                    except (OSError,ValueError):raise LabError("Current version has not responded; restart the lab.")
                try:
                    if self.busy(previous):raise LabError("The active version has a game or experiment running. Finish or cancel it before switching.")
                except (OSError,ValueError) as exc:
                    raise LabError("Cannot confirm the active version is idle. It has been left untouched.") from exc
            path=self.prepare(row)
            data=self.workspace/"data"/name
            data.mkdir(parents=True,exist_ok=True)
            env=os.environ.copy()
            env.pop("DATABASE_URL",None)
            env.update(PYTHONDONTWRITEBYTECODE="1",PYTHONPATH=str(path),CUDA_VISIBLE_DEVICES="-1",
                       CHESSLAB_ENGINE_DIR=env.get("CHESSLAB_ENGINE_DIR",str(self.original/"engines")),CHESSLAB_MODEL_DIR=env.get("CHESSLAB_MODEL_DIR",str(self.original/"model")),
                       CHESSLAB_DB=str(data/"games.sqlite3"))
            port=free_port()
            env["PORT"]=str(port)
            with (data/"server.log").open("a",encoding="utf-8") as log:
                process=subprocess.Popen([str(self.python),"-B",str(self.repo/"scripts"/"release_bootstrap.py"),
                                          str(path),str(self.original),name,str(port)],cwd=path,env=env,
                                         stdout=log,stderr=subprocess.STDOUT,creationflags=NO_WINDOW)
            new=Instance(name,row["commit"],port,process)
            deadline=time.monotonic()+25
            try:
                while time.monotonic()<deadline:
                    if process.poll() is not None:break
                    try:
                        if get_json(new.url+"/api/health",timeout=.7).get("ok"):
                            with urlopen(new.url,timeout=2) as response:
                                if response.status==200:break
                    except (OSError,ValueError):pass
                    time.sleep(.25)
                else:raise LabError("Release did not become ready within 25 seconds.")
                if process.poll() is not None:raise LabError("Release failed to start. See its isolated server log.")
                # Confirm readiness, then double-check old activity before stopping.
                if not get_json(new.url+"/api/health").get("ok"):raise LabError("Release not healthy.")
                if previous and previous.process.poll() is None and self.busy(previous):
                    raise LabError("A game or experiment started while switching; the old version remains active.")
                self.stop(previous)
                self.current=new
            except Exception:
                self.stop(new)
                raise
            return self.status()

    def close(self):
        with self.lock:
            self.stop(self.current);self.current=None


def serve(port,lab):
    html=(lab.repo/"scripts"/"version_lab.html").read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def send(self,status,content,body):
            self.send_response(status)
            self.send_header("Content-Type",content);self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)

        def json(self,status,body):
            self.send(status,"application/json",json.dumps(body).encode())

        def allowed_host(self):
            return self.headers.get("Host","") in (f"127.0.0.1:{port}",f"localhost:{port}")

        def do_GET(self):
            if not self.allowed_host():self.json(403,{"error":"Local access only"});return
            if self.path=="/":self.send(200,"text/html; charset=utf-8",html)
            elif self.path=="/api/versions":
                try:self.json(200,lab.status())
                except LabError as error:self.json(500,{"error":str(error)})
            elif self.path.startswith("/api/release-notes/"):
                try:self.json(200,lab.release_notes(self.path.removeprefix("/api/release-notes/")))
                except ReleaseNotFound as error:self.json(404,{"error":str(error)})
                except LabError as error:self.json(500,{"error":str(error)})
            else:self.json(404,{"error":"Not found"})

        def do_POST(self):
            if not self.allowed_host() or self.headers.get("Origin") not in (None,f"http://127.0.0.1:{port}",f"http://localhost:{port}"):
                self.json(403,{"error":"Local access only"});return
            if self.path!="/api/select" or self.headers.get("Content-Type","").split(";")[0]!="application/json":
                self.json(400,{"error":"Expected JSON version selection"});return
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=256:raise ValueError()
                value=json.loads(self.rfile.read(size))
                name=value["version"]
                if not isinstance(name,str) or not TAG.fullmatch(name):raise ValueError()
            except (ValueError,KeyError,TypeError):
                self.json(400,{"error":"Invalid release"});return
            try:self.json(200,lab.select(name))
            except LabError as error:self.json(409,{"error":str(error)})
            except (OSError,ValueError) as error:self.json(500,{"error":"Could not start release: "+str(error)[:200]})
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    print(f"ChessLab Version Lab: http://127.0.0.1:{port}",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close();lab.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8002)
    parser.add_argument("--workspace")
    opts=parser.parse_args()
    serve(opts.port,VersionLab(workspace=opts.workspace))
