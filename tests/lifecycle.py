
"""Exercise the actual Windows launchers, restart, and optional Chromium browser."""
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
TEMP = ROOT / "data" / "temp"
TOKEN = ROOT / "data" / "database" / "shutdown.token"
URL = "http://127.0.0.1:8766"
COMMAND = os.environ.get("ComSpec", "cmd.exe")


def request(method,path,body=None,headers=None):
    options = {"X-ClipForge":"1", **(headers or {})}
    if isinstance(body,dict):
        body = json.dumps(body).encode()
        options["Content-Type"] = "application/json"
    connection = http.client.HTTPConnection("127.0.0.1",8766,timeout=5)
    try:
        connection.request(method,path,body,options)
        response = connection.getresponse()
        result = response.read()
        if response.getheader("Content-Type","").startswith("application/json"):
            result = json.loads(result)
        return response.status,result
    finally:
        connection.close()


def wait_for(predicate,timeout=45):
    until = time.monotonic()+timeout
    while time.monotonic() < until:
        try:
            result = predicate()
            if result:
                return result
        except (ConnectionError,TimeoutError):
            pass
        time.sleep(.15)
    raise AssertionError("Timed out waiting for launcher or job state")


def state():
    status, data = request("GET","/api/projects")
    assert status == 200
    return data


def start(log):
    return subprocess.Popen([COMMAND,"/d","/c","start.bat","--headless"],cwd=ROOT,
                            stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)


def stop(expect_success=True):
    result = subprocess.run([COMMAND,"/d","/c","stop.bat"],cwd=ROOT,capture_output=True,
                            text=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
    assert (result.returncode == 0) == expect_success,(result.returncode,result.stdout,result.stderr)
    return result.stdout + result.stderr


def browser(work):
    candidates = [
        Path(os.environ.get("ProgramFiles","C:/Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)","C:/Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    ]
    executable = next((path for path in candidates if path.is_file()),None)
    if not executable:
        raise AssertionError("Chromium browser unavailable")
    result = subprocess.run(["node",str(ROOT/"tests"/"browser.cjs"),str(executable),str(work/"browser-profile")],
                            cwd=ROOT,capture_output=True,text=True,timeout=75,creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0 and "undo and redo verified" in result.stdout, (result.stdout,result.stderr)
    print(result.stdout.strip(),flush=True)


def main():
    try:
        with socket.create_connection(("127.0.0.1",8766),timeout=1):
            raise AssertionError("Port 8766 is already in use. Stop the application first.")
    except (ConnectionRefusedError,TimeoutError):
        pass
    process = None
    project = None
    with tempfile.TemporaryDirectory(prefix="lifecycle-",dir=TEMP,ignore_cleanup_errors=True) as directory:
        work = Path(directory)
        with (work/"launch.log").open("w+b") as log:
            try:
                process = start(log)
                wait_for(state)
                assert TOKEN.is_file()
                assert request("POST","/api/shutdown",headers={"X-ClipForge-Shutdown":"invalid"})[0] == 403
                with socket.create_connection(("127.0.0.1",8766),timeout=5) as connection:
                    connection.sendall(b"POST /api/upload HTTP/1.1\r\nHost: 127.0.0.1:8766\r\n"
                                       b"X-ClipForge: 1\r\nX-ClipForge-Filename: stalled.mp4\r\n"
                                       b"Content-Length: 1024\r\n\r\nx")
                    active = wait_for(lambda: state()["active"])
                    assert "job is active" in stop(False)
                    assert request("POST",f"/api/projects/{active}/cancel")[0] == 200
                wait_for(lambda: not state()["active"])
                assert request("DELETE",f"/api/projects/{active}")[0] == 200
                fixture = work/"fixture.mp4"
                subprocess.run(["ffmpeg","-nostdin","-v","error","-y","-f","lavfi","-i",
                                "testsrc2=size=320x180:rate=30","-t","2","-c:v","libx264",str(fixture)],
                               check=True,cwd=ROOT)
                from urllib.parse import quote
                status, job = request("POST","/api/upload",fixture.read_bytes(),
                                      {"X-ClipForge-Filename":"Lifecycle project.mp4",
                                       "X-ClipForge-Settings":quote(json.dumps({"mode":"audio","performance":"fast","resolution":480}))})
                assert status == 202,job
                project = job["id"]
                wait_for(lambda: not state()["active"])
                saved = next(item for item in state()["projects"] if item["id"] == project)
                assert saved["state"] == "done", saved
                if "--browser" in sys.argv:
                    browser(work)
                stop()
                assert process.wait(timeout=15) == 0 and not TOKEN.exists()
                process = start(log)
                data = wait_for(state)
                assert any(item["id"] == project and item["clips"] for item in data["projects"])
                assert request("DELETE",f"/api/projects/{project}")[0] == 200
                project = None
                stop()
                assert process.wait(timeout=15) == 0 and not TOKEN.exists()
                print("Port 8766, authenticated stop, active-job protection and restart persistence verified.",flush=True)
            except Exception:
                log.seek(0)
                print(log.read().decode("utf-8",errors="replace"),file=sys.stderr)
                raise
            finally:
                if process and process.poll() is None:
                    try:
                        if project and not state()["active"]:
                            request("DELETE",f"/api/projects/{project}")
                        stop()
                        process.wait(timeout=15)
                    except (AssertionError, OSError, subprocess.TimeoutExpired):
                        pass


if __name__ == "__main__":
    main()
