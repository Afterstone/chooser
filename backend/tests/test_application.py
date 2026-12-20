from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chooser.application import Settings, create_app
from chooser.launcher import launch


def test_local_launch_uses_configured_data_directory_and_loopback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHOOSER_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("CHOOSER_SHARE_URL", raising=False)
    monkeypatch.delenv("CHOOSER_LLM_REMOTE_MODEL", raising=False)
    server = launch([], choose=None)
    assert server.host == "127.0.0.1"
    assert server.settings == Settings(data_dir=tmp_path, share_url="http://127.0.0.1:8000")


def test_shared_launch_selects_the_only_address_or_requires_a_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CHOOSER_SHARE_URL", raising=False)
    addresses = ["192.0.2.10", "192.0.2.11"]
    server = launch(addresses[:1], choose=None)
    assert server.host == "0.0.0.0"  # nosec B104
    assert server.settings.share_url == "http://192.0.2.10:8000"
    with pytest.raises(ValueError, match="CHOOSER_SHARE_URL"):
        launch(addresses, choose=None)
    assert launch(addresses, choose=lambda options: options[1]).settings.share_url == "http://192.0.2.11:8000"
    monkeypatch.setenv("CHOOSER_SHARE_URL", "http://meeting.local:8000/")
    assert launch(addresses, choose=None).settings.share_url == "http://meeting.local:8000"


def test_fresh_home_lists_no_experiments(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "new", share_url="http://192.0.2.10:8000")
    with TestClient(create_app(settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as home:
        response = home.get("/api/experiments")

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    ("peer", "host", "origin"),
    [
        ("192.0.2.20", "localhost:8000", "http://localhost:8000"),
        ("127.0.0.1", "192.0.2.10:8000", "http://192.0.2.10:8000"),
        ("127.0.0.1", "localhost:8000", "http://example.org"),
        ("127.0.0.1", "localhost:8001", "http://localhost:8001"),
    ],
)
def test_home_requires_local_peer_host_and_origin(tmp_path: Path, peer: str, host: str, origin: str) -> None:
    settings = Settings(data_dir=tmp_path, share_url="http://192.0.2.10:8000")
    with TestClient(create_app(settings), base_url="http://localhost:8000", client=(peer, 50000)) as home:
        response = home.get("/api/experiments", headers={"host": host, "origin": origin})

    assert response.status_code == 404


def test_host_creates_an_experiment_and_recovers_its_link_after_restart(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, share_url="http://192.0.2.10:8000")
    with TestClient(create_app(settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as home:
        response = home.post("/api/experiments", json={"name": "Retro", "creator": "Ann"})
        assert response.status_code == 201
        created = response.json()
        assert created["link"].startswith(f"{settings.share_url}/e/{created['experiment']}#k=")
        assert response.headers["cache-control"] == "no-store"

    with TestClient(create_app(settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as home:
        response = home.get("/api/experiments")
        assert response.headers["cache-control"] == "no-store"
        (summary,) = response.json()
        assert summary["id"] == created["experiment"]
        assert summary["name"] == "Retro"
        assert summary["stage"] == "setup"
        assert summary["facilitators"] == [{"name": "Ann", "link": created["link"]}]


@pytest.mark.parametrize(
    ("fields", "status", "error"),
    [({"name": " "}, 422, "Invalid"), ({"template": "missing"}, 404, "NotFound"), ({"unexpected": "private"}, 422, "InvalidRequest")],
)
def test_rejected_creation_returns_only_a_public_error(tmp_path: Path, fields: dict[str, str], status: int, error: str) -> None:
    settings = Settings(data_dir=tmp_path, share_url="http://192.0.2.10:8000")
    with TestClient(create_app(settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as home:
        response = home.post("/api/experiments", json={"name": "Retro", "creator": "Ann", **fields})
        assert response.status_code == status
        assert response.json()["error"] == error
        assert "private" not in response.text
        assert response.headers["cache-control"] == "no-store"
        assert home.get("/api/experiments").json() == []
