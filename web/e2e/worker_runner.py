"""E2E-only graceful lifecycle around the real production Worker entry point."""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server.worker import Worker, main

stop_file = Path(sys.argv[1])
original = Worker.run_forever

def controlled_run(worker):
    finished = threading.Event()
    def watch():
        while not finished.wait(0.1):
            if stop_file.is_file():
                worker.stop()
                return
    monitor = threading.Thread(target=watch, daemon=True)
    monitor.start()
    try:
        return original(worker)
    finally:
        finished.set()
        monitor.join(timeout=2)

Worker.run_forever = controlled_run
main()
