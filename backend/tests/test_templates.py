from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chooser.application import Settings, create_app

CONFIG = {
    "axes": [{"name": "Cost", "prompt": "Which costs more?", "low": "Cheap", "high": "Expensive", "desirable": "low", "id": None}],
    "minimum_quota": 7,
    "ai_clustering_allowed": True,
}


@pytest.fixture
def home(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(data_dir=tmp_path, share_url="http://192.0.2.10:8000")
    with TestClient(create_app(settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        yield client


def test_host_saves_and_lists_a_template(home: TestClient) -> None:
    response = home.post("/api/templates", json={"name": "Budget", "config": CONFIG})
    assert response.status_code == 201
    template = response.json()
    assert template["name"] == "Budget"
    assert template["config"] == CONFIG
    assert home.get("/api/templates").json() == [template]


def test_template_from_experiment_copies_configuration_without_roster_or_axis_ids(home: TestClient) -> None:
    original = home.post("/api/templates", json={"name": "Budget", "config": CONFIG}).json()
    created = home.post("/api/experiments", json={"name": "Retro", "creator": "Ann", "template": original["id"]}).json()

    response = home.post("/api/templates", json={"name": "Copy", "experiment": created["experiment"]})

    assert response.status_code == 201
    assert response.json()["config"] == CONFIG
    assert set(response.json()) == {"name", "config", "id", "created_at"}
    assert response.json()["id"] != original["id"]


def test_creator_opens_the_copied_configuration_before_joining(home: TestClient) -> None:
    template = home.post("/api/templates", json={"name": "Budget", "config": CONFIG}).json()
    created = home.post("/api/experiments", json={"name": "Retro", "creator": "Ann", "template": template["id"]}).json()
    token = created["link"].split("#k=")[1]

    response = home.get(f"http://192.0.2.10:8000/api/e/{created['experiment']}", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    view = response.json()
    assert view["me"]["joined"] is False
    assert view["config"]["axes"][0]["id"]
    assert view["config"]["minimum_quota"] == 7
    assert view["people"][0]["link"] == created["link"]
    assert "token" not in view["people"][0]


@pytest.mark.parametrize("source", [{}, {"config": CONFIG, "experiment": "other"}, {"config": {**CONFIG, "ai_clustering_allowed": "false"}}])
def test_template_requires_one_well_formed_source(home: TestClient, source: dict[str, object]) -> None:
    response = home.post("/api/templates", json={"name": "Budget", **source})

    assert response.status_code == 422
    assert response.json()["error"] == "InvalidRequest"
    assert home.get("/api/templates").json() == []
