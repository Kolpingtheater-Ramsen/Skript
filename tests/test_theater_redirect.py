import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import app as application
from theater_redirect import parse_target

TARGET = "https://app.example/"
PROJECT_ROOT = Path(application.__file__).resolve().parent
PAGES = [
    "/", "/index.html", "/viewer.html", "/viewer2.html", "/suggestor.html",
    "/convert.html", "/templates/index.html", "/stats.html",
]


@pytest.fixture(autouse=True)
def project_directory(monkeypatch):
    monkeypatch.chdir(PROJECT_ROOT)


@pytest.fixture
def client():
    return application.app.test_client()


@pytest.fixture
def redirecting(monkeypatch):
    monkeypatch.setattr(application.config, "REDIRECT_TARGET", TARGET)


def embedded_target(response):
    """The address the page moves on to, as its script gets it."""
    body = response.get_data(as_text=True)
    return json.loads(body.split("const target = ", 1)[1].split("\n", 1)[0])


def test_is_off_by_default(client):
    assert application.config.REDIRECT_TARGET is None
    for path in ["/", "/index.html", "/viewer.html", "/viewer2.html", "/suggestor.html", "/convert.html", "/errors.html"]:
        response = client.get(f"{path}?play=winterstueck2026")
        assert response.status_code == 200
        assert "Cache-Control" not in response.headers
    assert client.get("/sw.js").data == (PROJECT_ROOT / "sw.js").read_bytes()
    assert client.get("/umzug").status_code == 404
    assert client.get("/umzug.html").status_code == 404


@pytest.mark.parametrize("value,expected", [
    (None, None),
    ("", None),
    ("  ", None),
    ("https://app.example", TARGET),
    (" https://app.example/ ", TARGET),
    ("https://app.example:8443/theater/", "https://app.example:8443/theater/"),
    ("http://localhost:8080", "http://localhost:8080/"),
    ("http://127.0.0.1:8080/", "http://127.0.0.1:8080/"),
    ("http://app.example/", None),
    ("http://localhost.app.example/", None),
    ("http://localhost@app.example/", None),
    ("https://user:secret@app.example/", None),
    ("https://app.example/?next=1", None),
    ("https://app.example/#start", None),
    ("https://app.example:port/", None),
    ("https://", None),
    ("app.example", None),
    ("//app.example/", None),
    ("javascript:alert(1)", None),
])
def test_accepts_only_plain_https_targets(value, expected):
    assert parse_target(value) == expected


@pytest.mark.parametrize("path", PAGES)
def test_pages_redirect_temporarily(client, redirecting, path):
    response = client.get(f"{path}?play=winterstueck2026&display=links")
    assert response.status_code == 302
    assert response.headers["Location"] == "/umzug?play=winterstueck2026"
    assert response.headers["Cache-Control"] == "no-store"
    assert client.get(path).headers["Location"] == "/umzug"


@pytest.mark.parametrize("query,play_id", [
    ("?play=winterstueck2026", "winterstueck2026"),
    ("?play=sommerstueck2024", "sommerstueck2024"),
    # "default" exists only here, as a second name of the summer play.
    ("?play=default", "sommerstueck2026"),
    # Unknown here, but perhaps written in the app; otherwise it shows its list.
    ("?play=winterstueck2027", "winterstueck2027"),
    ("?play=https://evil.example/", "unbekannt"),
    ("?play=//evil.example", "unbekannt"),
    ("?play=../../accounts/x", "unbekannt"),
    ("?play=a%26target%3Dtheaterapp%3A%2F%2Fapp%2Faccounts%2Fx", "unbekannt"),
    ("?play=%22%3E%3C/script%3E%3Cscript%3Ealert(1)%3C/script%3E", "unbekannt"),
    ("?play=x%0d%0aLocation:%20https://evil.example", "unbekannt"),
    ("?play=" + "a" * 129, "unbekannt"),
])
def test_play_opens_in_the_app(client, redirecting, query, play_id):
    first = client.get(f"/{query}")
    assert first.headers["Location"].startswith("/umzug?play=")

    response = client.get(first.headers["Location"])
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    address = embedded_target(response)
    # The exact form the theater app expects (test/script_link_test.dart there).
    assert address == f"https://app.example/?target=theaterapp%3A%2F%2Fapp%2Fproductions%2F{play_id}"
    assert parse_qs(urlsplit(address).query) == {"target": [f"theaterapp://app/productions/{play_id}"]}
    assert response.get_data(as_text=True).count(f'href="{address}"') == 1
    assert "evil.example" not in response.get_data(as_text=True)


@pytest.mark.parametrize("query", ["", "?play=", "?play=%20", "?target=https://evil.example/", "?next=//evil.example"])
def test_without_a_play_the_app_itself_opens(client, redirecting, query):
    response = client.get("/" + query, follow_redirects=True)
    assert response.status_code == 200
    assert embedded_target(response) == TARGET
    assert "evil.example" not in response.get_data(as_text=True)


def test_worker_is_replaced_directly(client, redirecting):
    response = client.get("/sw.js", headers={"If-Modified-Since": "Fri, 01 Jan 2100 00:00:00 GMT"})
    assert response.status_code == 200
    assert response.mimetype == "text/javascript"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.data == (PROJECT_ROOT / "sw-umzug.js").read_bytes()


def test_data_and_admin_routes_stay_available(client, redirecting):
    plays = client.get("/api/plays")
    assert plays.status_code == 200
    assert {"default", "winterstueck2026"} <= {play["id"] for play in plays.get_json()}
    assert client.get("/api/script/winterstueck2026").get_json()
    assert client.get("/plays.json").status_code == 200
    assert client.get("/static/data/winterstueck2026.csv").status_code == 200
    assert client.get("/errors.html").status_code == 200
    assert client.get("/api/admin/client-errors").status_code == 401
    assert client.post("/api/client-errors", data="text").status_code == 415
    assert client.post("/").status_code == 405


def test_live_sync_stays_available(redirecting):
    socket = application.socketio.test_client(application.app)
    try:
        socket.emit("join_play", {"playId": "winterstueck2026"})
        assert [event["name"] for event in socket.get_received()] == ["set_director"]
    finally:
        socket.disconnect()
