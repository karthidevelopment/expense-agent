"""API tests. Every request is made by a logged-in user (see make_client in conftest.py)."""
import pytest


@pytest.fixture
def client(make_client):
    return make_client("a@example.com")


def add(client, **overrides):
    body = {"amount": 820, "category": "Food", "note": "Zomato", "spent_on": "2026-12-18"}
    body.update(overrides)
    return client.post("/expenses", json=body)


def test_health_needs_no_login(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_add_returns_201(client):
    r = add(client)
    assert r.status_code == 201
    assert r.json()["amount"] == 820.0


def test_find_edit_undo_flow(client):
    add(client)
    found = client.get("/expenses/search", params={"text": "zom"}).json()
    assert len(found) == 1

    r = client.patch(f"/expenses/{found[0]['id']}", json={"amount": 280})
    assert r.json()["amount"] == 280.0
    assert r.json()["note"] == "Zomato"          # untouched fields kept

    edit_change = client.get("/history").json()[0]
    assert edit_change["action"] == "edit"
    r = client.post(f"/history/{edit_change['id']}/undo")
    assert r.json()["amount"] == 820.0


def test_summary(client):
    add(client, amount=450, note="Swiggy")
    add(client, amount=230, category="Transport", note="Uber")
    data = client.get("/summary", params={"month": "2026-12"}).json()
    assert data["total"] == 680.0
    assert data["by_category"] == {"Food": 450.0, "Transport": 230.0}


def test_bad_input_is_400(client):
    r = client.get("/expenses", params={"month": "bad"})
    assert r.status_code == 400
    assert "YYYY-MM" in r.json()["detail"]
    assert add(client, amount=-5).status_code == 400


def test_wrong_type_is_422(client):
    assert add(client, amount="abc").status_code == 422


def test_missing_is_404(client):
    assert client.delete("/expenses/99").status_code == 404
    assert client.post("/history/99/undo").status_code == 404


def test_everything_needs_login(client):
    client.post("/auth/logout")
    for method, url in [
        ("get", "/expenses"), ("get", "/expenses/search"), ("get", "/summary?month=2026-12"),
        ("get", "/history"), ("post", "/history/1/undo"), ("delete", "/expenses/1"),
    ]:
        assert getattr(client, method)(url).status_code == 401, url
    assert add(client).status_code == 401
    assert client.post("/chat", json={"message": "hi"}).status_code == 401
