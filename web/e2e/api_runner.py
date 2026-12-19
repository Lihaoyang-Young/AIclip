"""Test-only cooperative lifecycle around the real Uvicorn application."""
import os
import sys
import threading
from pathlib import Path
import uvicorn
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
server = uvicorn.Server(uvicorn.Config(
    'server.app:app', host='127.0.0.1',
    port=int(os.environ.get('AICLIP_E2E_API_PORT', '18002')),
))
finished = threading.Event()
def watch():
    while not finished.wait(0.1):
        if Path(sys.argv[1]).is_file():
            server.should_exit = True
            return
monitor = threading.Thread(target=watch, daemon=True)
monitor.start()
try:
    server.run()
finally:
    finished.set()
    monitor.join(timeout=2)
