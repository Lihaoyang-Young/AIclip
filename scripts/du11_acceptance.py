"""Local DU11 runner. Only explicit actions in the UI submit provider requests."""
import argparse, os, sys, time, tempfile, subprocess, shutil, socket, webbrowser
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
from dotenv import dotenv_values
import requests


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Start isolated services without credentials, then stop")
    mode.add_argument("--real", action="store_true", help="Start local UI with real provider access")
    check = parser.parse_args().check
    url = "http://127.0.0.1:18112"
    if not (root / "web/dist/index.html").is_file():
        sys.exit("Missing web/dist. Build the frontend first.")
    env = {k:v for k,v in os.environ.items() if not k.startswith("AICLIP_") and k != "DASHSCOPE_API_KEY"}
    for cmd in ("ffmpeg", "ffprobe"):
        if not shutil.which(cmd, path=env["PATH"]):
            sys.exit("Missing " + cmd)
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 18112))
        except OSError:
            sys.exit("Port 18112 is unavailable. Stop the previous acceptance instance first.")
    if not check:
        key = os.getenv("DASHSCOPE_API_KEY","").strip()
        if not key:
            source = root / ".env"
            key = (dotenv_values(source, interpolate=False).get("DASHSCOPE_API_KEY") or "").strip()
        if not key:
            sys.exit("Missing DASHSCOPE_API_KEY. Set it locally in the repository .env.")
        try:
            requests.get("https://dashscope.aliyuncs.com/", timeout=8, allow_redirects=False)
        except requests.RequestException as exc:
            sys.exit("DashScope network check failed: " + type(exc).__name__ + ". No jobs submitted.")
        env["DASHSCOPE_API_KEY"] = key
    env.update(AICLIP_SECURE_COOKIES="0", PYTHONUTF8="1", AICLIP_GENERATION_MODEL="wan2.6-t2v")
    local = build_opener(ProxyHandler({}))
    (root / "outputs").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root / "outputs") as tmp:
        env["AICLIP_DATA_DIR"] = tmp if check else str(root / "data/du11-acceptance")
        procs = []
        try:
            api = subprocess.Popen([sys.executable,"-m","uvicorn","server.app:app","--host","127.0.0.1","--port","18112","--no-access-log"],env=env)
            procs.append(api)
            for _ in range(100):
                if api.poll() is not None:
                    sys.exit("API startup failed")
                try:
                    with local.open(url+"/api/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(.2)
            else:
                sys.exit("API timeout")
            with local.open(url,timeout=4) as page:
                if b'id="root"' not in page.read():
                    sys.exit("Missing SPA")
            worker = subprocess.Popen([sys.executable,"-c","from server.worker import main; main()"],env=env)
            procs.append(worker)
            time.sleep(3)
            if worker.poll() is not None or api.poll() is not None:
                sys.exit("Worker startup failed")
            print("DU11 API + SPA + Worker ready", url, flush=True)
            if not check:
                print("Real mode. AI suggestions and confirmed generation may incur charges. Ctrl+C to stop.", flush=True)
                webbrowser.open(url)
                while all(p.poll() is None for p in procs):
                    time.sleep(1)
                sys.exit("A service exited unexpectedly.")
        except KeyboardInterrupt:
            pass
        finally:
            for p in reversed(procs):
                if p.poll() is None:
                    p.terminate()
                p.wait(timeout=10)



if __name__ == "__main__":
    main()
