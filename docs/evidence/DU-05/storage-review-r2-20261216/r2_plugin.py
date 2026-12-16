"""Force every review process, including unchanged external R1 tests, to target R2."""
import hashlib
import json
from pathlib import Path
import subprocess
import server.storage as storage

ROOT = Path(__file__).resolve().parents[4]
SHA = "67ee8f35e29da436a67094d31e7ecf992527cf24"


def pytest_sessionstart(session):
    assert Path.cwd().resolve() == ROOT
    assert Path(storage.__file__).resolve() == ROOT / "server/storage.py"
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == SHA
    print("R2_PRODUCT_GUARD " + json.dumps({
        "sha": SHA, "storage_module": str(Path(storage.__file__).resolve()),
        "storage_raw_sha256": hashlib.sha256(Path(storage.__file__).read_bytes()).hexdigest(),
    }))
