import os
import tempfile

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from counterpoint import app as appmod  # noqa: E402

client = TestClient(appmod.app)


def test_admin_password_lifecycle():
    if appmod.ADMIN_PASSWORD:
        return
    assert client.get("/api/admin/auth").json()["required"] is False
    assert client.put("/api/admin/password", json={"password": "abc"}).status_code == 400
    assert client.put("/api/admin/password", json={"password": "secret-1"}).json() == {"required": True}
    assert client.get("/api/admin/sources").status_code == 401
    h = {"X-Admin-Password": "secret-1"}
    assert client.get("/api/admin/sources", headers=h).status_code == 200
    assert client.get("/api/admin/auth", headers={"X-Admin-Password": "nope"}).json()["ok"] is False
    assert "admin_password_hash" not in str(client.get("/api/admin/export", headers=h).json())
    assert client.put("/api/admin/password", json={"password": ""}, headers=h).json() == {"required": False}
    assert client.get("/api/admin/sources").status_code == 200
