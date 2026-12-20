from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chooser.application import Settings, create_app
from chooser.launcher import launch

CONFIG = {"axes": [{"name": "Cost", "prompt": "Which costs more?", "low": "Cheap", "high": "Expensive"}], "minimum_quota": 5, "ai_clustering_allowed": True}


def bearer(link: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + link.split("#k=")[1]}


@pytest.fixture
def lobby(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, str]]:
    monkeypatch.setenv("CHOOSER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CHOOSER_SHARE_URL", "http://192.0.2.10:8000")
    monkeypatch.setenv("CHOOSER_LLM_REMOTE_MODEL", "openrouter/example/model")
    settings = launch([], choose=None).settings
    with TestClient(create_app(settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        created = client.post("/api/experiments", json={"name": "Retro", "creator": "Ann"}).json()
        client.headers.update(bearer(created["link"]))
        yield client, f"/api/e/{created['experiment']}"


def test_join_returns_the_current_view_and_can_be_repeated(lobby: tuple[TestClient, str]) -> None:
    client, path = lobby
    joined = client.post(f"{path}/join", json={})
    assert joined.status_code == 200
    assert joined.json()["me"]["joined"] is True
    assert joined.json() == client.get(path).json() == client.post(f"{path}/join", json={}).json()


def test_stale_save_returns_the_latest_configuration_and_links(lobby: tuple[TestClient, str]) -> None:
    client, path = lobby
    saved = client.put(f"{path}/config", json={"config": CONFIG, "revision": 0})
    assert saved.status_code == 200
    assert saved.json()["config_revision"] == 1
    assert saved.json()["config"]["axes"][0]["id"]
    stale = client.put(f"{path}/config", json={"config": {**CONFIG, "minimum_quota": 9}, "revision": 0})
    assert stale.status_code == 409
    assert stale.json() == {"error": "StaleConfig", "view": saved.json()}
    assert client.get(path).json() == saved.json()


def test_join_requires_consent_answer_when_remote_clustering_is_enabled(lobby: tuple[TestClient, str]) -> None:
    client, path = lobby
    view = client.put(f"{path}/config", json={"config": CONFIG, "revision": 0}).json()
    assert view["ai_provider"] == "OpenRouter"
    assert view["me"]["consent_needed"] is True
    refused = client.post(f"{path}/join", json={})
    assert refused.status_code == 422
    assert refused.json() == {"error": "Invalid", "view": view, "problems": ["ai_consent: required"]}
    joined = client.post(f"{path}/join", json={"ai_consent": False}).json()
    assert joined["me"]["joined"] is True
    assert joined["me"]["ai_consent"] is False
    assert joined["consent"] is None


def test_added_participant_sees_no_links_and_only_their_own_consent(lobby: tuple[TestClient, str]) -> None:
    client, path = lobby
    client.put(f"{path}/config", json={"config": CONFIG, "revision": 0})
    client.post(f"{path}/join", json={"ai_consent": True})
    added = client.post(f"{path}/participants", json={"name": "Bob"})
    assert added.status_code == 200
    ann, bob = added.json()["people"]
    headers = bearer(bob["link"])
    joined = client.post(f"{path}/join", json={"ai_consent": False}, headers=headers).json()
    assert joined["me"]["name"] == "Bob"
    assert joined["me"]["ai_consent"] is False
    assert joined["people"] == [{**ann, "link": None}, {**bob, "link": None, "joined": True}]
    current = client.get(path).json()
    assert current["me"]["ai_consent"] is True
    assert current["consent"] is None
    assert all("ai_consent" not in person for person in current["people"])


def test_self_demotion_immediately_hides_links_and_revokes_roster_access(lobby: tuple[TestClient, str]) -> None:
    client, path = lobby
    view = client.post(f"{path}/participants", json={"name": "Bob", "facilitator": True}).json()
    role = f"{path}/participants/{view['me']['participant']}/role"
    response = client.put(role, json={"facilitator": False, "contributing": True})
    assert response.status_code == 200
    assert response.json()["me"]["facilitator"] is False
    assert all(p["link"] is None for p in response.json()["people"])
    denied = client.post(f"{path}/participants", json={"name": "Cat"})
    assert denied.status_code == 403
    assert denied.json() == {"error": "NotFacilitator"}
    assert client.get(path).json() == response.json()


def test_removal_revokes_the_link_and_preserves_the_last_facilitator(lobby: tuple[TestClient, str]) -> None:
    client, path = lobby
    ann, bob = client.post(f"{path}/participants", json={"name": "Bob"}).json()["people"]
    removed = client.delete(f"{path}/participants/{bob['id']}")
    assert removed.status_code == 200
    assert removed.json()["people"] == [ann]
    assert client.get(path, headers=bearer(bob["link"])).status_code == 401
    refused = client.delete(f"{path}/participants/{ann['id']}")
    assert refused.status_code == 409
    assert refused.json() == {"error": "LastFacilitator", "view": removed.json()}


@pytest.mark.parametrize("authorization", [None, "Basic abc", "Bearer unknown", "other_experiment"])
def test_invalid_links_return_the_same_error_even_on_localhost(tmp_path: Path, authorization: str | None) -> None:
    settings = Settings(data_dir=tmp_path, share_url="http://192.0.2.10:8000")
    with TestClient(create_app(settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        created = client.post("/api/experiments", json={"name": "Retro", "creator": "Ann"}).json()
        if authorization == "other_experiment":
            other = client.post("/api/experiments", json={"name": "Planning", "creator": "Bob"}).json()
            authorization = "Bearer " + other["link"].split("#k=")[1]
        headers = {"Authorization": authorization} if authorization else {}
        response = client.get(f"/api/e/{created['experiment']}", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"error": "UnknownLink"}
