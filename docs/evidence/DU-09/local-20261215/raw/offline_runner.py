"""In-memory ASGI tests without a Windows loopback wakeup socket.

Sandbox loopback is unavailable. This test-only event loop polls IOCP at 10ms
instead of using asyncio's socketpair wakeup. It creates no network capability,
does not change HTTP transport or handlers, and is NOT browser/server evidence.
"""
import asyncio
import os
import runpy
import sys

class OfflineLoop(asyncio.ProactorEventLoop):
    def __init__(self):
        super().__init__()
        actual_select = self._proactor.select
        self._proactor.select = lambda timeout=None: actual_select(0.01 if timeout is None else min(timeout, 0.01))
    def _make_self_pipe(self):
        from types import SimpleNamespace
        self._csock = SimpleNamespace(fileno=lambda: -1)
    def _close_self_pipe(self):
        pass
    def _write_to_self(self):
        pass
    def _loop_self_reading(self, f=None):
        pass

class OfflinePolicy(asyncio.WindowsProactorEventLoopPolicy):
    _loop_factory = OfflineLoop

asyncio.set_event_loop_policy(OfflinePolicy())
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
sys.path.insert(0, os.getcwd())
if sys.argv[1] == 'pytest':
    import pytest
    raise SystemExit(pytest.main(sys.argv[2:]))
script = sys.argv.pop(1)
runpy.run_path(script, run_name='__main__')
