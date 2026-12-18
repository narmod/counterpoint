import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from counterpoint import __version__  # noqa: E402
from counterpoint.app import app  # noqa: E402

STATIC = Path(__file__).resolve().parent.parent / "counterpoint" / "static"


def test_service_worker_served_at_root_with_version():
    with TestClient(app) as c:
        r = c.get("/sw.js")
        assert r.status_code == 200
        assert "javascript" in r.headers["content-type"]
        assert f'"{__version__}"' in r.text and "__VERSION__" not in r.text


def test_manifest_is_installable():
    with TestClient(app) as c:
        m = c.get("/manifest.webmanifest").json()
    sizes = {i["sizes"] for i in m["icons"] if i["type"] == "image/png"}
    assert {"192x192", "512x512"} <= sizes
    assert any(i.get("purpose") == "maskable" for i in m["icons"])
    assert m["display"] == "standalone" and m["start_url"]
    for i in m["icons"]:
        assert (STATIC.parent / i["src"]).exists() or (STATIC / i["src"].removeprefix("static/")).exists()


def test_shell_files_exist():
    sw = (STATIC / "sw.js").read_text()
    files = json.loads("[" + sw.split("SHELL_FILES = [")[1].split("];")[0].rstrip().rstrip(",") + "]")
    for f in files:
        if f.startswith("static/"):
            assert (STATIC / f.removeprefix("static/")).exists(), f
