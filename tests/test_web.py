import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event

import pytest

from pi_display import refresh, web
from pi_display.publisher import build_output_payloads
from pi_display.web import create_app

AUTH = {"Authorization": "Bearer test-operator"}
MP4 = b"\x00\x00\x00\x18ftypisom" + b"\r\nvideo bytes\r\n" * 50000


def test_video_upload_and_association_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("ACW_OPERATOR_TOKEN", "test-operator")
    root_dir = tmp_path
    public_dir = root_dir / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    (public_dir / "index.html").write_text(
        "<!doctype html><title>ACW</title>", encoding="utf-8"
    )

    events_payload, slides_payload = build_output_payloads(
        [
            {
                "id": "event-jazz-night-2026-06-01",
                "title": "Jazz Night",
                "category": "Music",
                "dateText": "01 Jun 2026",
            }
        ],
        videos={},
        associations={},
        include_classes=False,
    )
    (public_dir / "events.json").write_text(
        json.dumps(events_payload), encoding="utf-8"
    )
    (public_dir / "slides.json").write_text(
        json.dumps(slides_payload), encoding="utf-8"
    )

    app = create_app(root_dir)
    client = app.test_client()

    upload_response = client.post(
        "/api/videos",
        headers=AUTH, data={"file": (BytesIO(MP4), "jazz-night.mp4", "video/mp4")},
    )
    assert upload_response.status_code == 201
    assert upload_response.get_json()["slidesUpdated"] is True
    video_id = upload_response.get_json()["video"]["id"]

    association_response = client.put(
        "/api/video-associations/event-jazz-night-2026-06-01",
        headers=AUTH, json={"videoId": video_id},
    )
    assert association_response.status_code == 200
    assert association_response.get_json()["eventId"] == "event-jazz-night-2026-06-01"
    assert association_response.get_json()["slidesUpdated"] is True

    slides_response = client.get("/api/slides")
    assert slides_response.status_code == 200
    assert [slide["type"] for slide in slides_response.get_json()["slides"]] == [
        "video",
        "event",
    ]
    assert (
        slides_response.get_json()["slides"][0]["eventId"]
        == "event-jazz-night-2026-06-01"
    )
    assert slides_response.get_json()["slides"][0]["src"].startswith(
        "./cache/videos/jazz-night-"
    )
    written_slides = json.loads(
        (public_dir / "slides.json").read_text(encoding="utf-8")
    )
    assert [slide["type"] for slide in written_slides["slides"]] == [
        "video",
        "event",
    ]

    videos_response = client.get("/api/videos")
    assert videos_response.status_code == 200
    assert videos_response.get_json()["items"][0]["id"] == video_id

    associations_response = client.get("/api/video-associations")
    assert (
        associations_response.get_json()["items"]["event-jazz-night-2026-06-01"]
        == video_id
    )

    clear_response = client.delete(
        "/api/video-associations/event-jazz-night-2026-06-01", headers=AUTH
    )
    assert clear_response.status_code == 200
    assert clear_response.get_json()["slidesUpdated"] is True

    cleared_slides_response = client.get("/api/slides")
    assert [
        slide["type"] for slide in cleared_slides_response.get_json()["slides"]
    ] == ["event"]
    cleared_written_slides = json.loads(
        (public_dir / "slides.json").read_text(encoding="utf-8")
    )
    assert [slide["type"] for slide in cleared_written_slides["slides"]] == [
        "event"
    ]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ACW_OPERATOR_TOKEN", "test-operator")
    monkeypatch.setattr(refresh, "scrape_events", lambda *a, **k: [{"id": "one", "title": "Music"}])
    refresh.refresh_site(tmp_path)
    return create_app(tmp_path)


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/videos"), ("PUT", "/api/video-associations/one"),
    ("DELETE", "/api/video-associations/one")
])
def test_writes_require_operator(app, method, path):
    client = app.test_client()
    for headers in [{}, {"Authorization": "Bearer wrong"}]:
        assert client.open(path, method=method, headers=headers).status_code == 403
    assert client.get("/api/slides").get_json()["total"] == 1
    assert app.database.list_videos() == []
    assert not list(app.config.video_dir.iterdir())


def test_default_is_read_only(tmp_path, monkeypatch):
    monkeypatch.delenv("ACW_OPERATOR_TOKEN", raising=False)
    client = create_app(tmp_path).test_client()
    assert not client.get("/display-config.json").get_json()["videoAdmin"]
    assert client.post("/api/videos", headers=AUTH).status_code == 403
    assert client.get("/api/slides").status_code == 503


def upload(client, body=MP4, filename="clip.mp4", mime="video/mp4"):
    return client.post("/api/videos", headers=AUTH, data={"file": (BytesIO(body), filename, mime)})


def test_invalid_uploads_leave_no_files(app, monkeypatch):
    client = app.test_client()
    assert upload(client, b"wrong").status_code == 415
    assert upload(client, filename="clip.html").status_code == 415
    assert upload(client, mime="text/html").status_code == 415
    monkeypatch.setattr(web, "MAX_UPLOAD", 1024)
    assert upload(client).status_code == 413
    monkeypatch.setattr(web, "DISK_RESERVE", 10**18)
    assert upload(client, MP4[:50]).status_code == 507
    assert not list(app.config.video_dir.iterdir())
    assert app.database.list_videos() == []


def test_streaming_video_and_ranges(app):
    client = app.test_client()
    src = upload(client).get_json()["video"]["src"][1:]
    with client.get(src) as full:
        assert full.is_streamed
        assert full.data == MP4
    with client.get(src, headers={"Range": "bytes=123-299"}) as part:
        assert part.status_code == 206
        assert part.headers["Content-Range"] == f"bytes 123-299/{len(MP4)}"
        assert part.data == MP4[123:300]
    assert client.get(src, headers={"Range": "bytes=9999999-"}).status_code == 416


def test_refresh_during_edit_keeps_both_changes(app, tmp_path, monkeypatch):
    video = upload(app.test_client()).get_json()["video"]["id"]
    entered, resume = Event(), Event()
    original = refresh.write_json_atomic

    def pause_before_slides(path, payload):
        if path.name == "slides.json":
            entered.set()
            assert resume.wait(5)
        original(path, payload)

    monkeypatch.setattr(refresh, "write_json_atomic", pause_before_slides)
    monkeypatch.setattr(refresh, "scrape_events", lambda *a, **k: [{"id": "one", "title": "New"}])
    with ThreadPoolExecutor(2) as pool:
        job = pool.submit(refresh.refresh_site, tmp_path)
        assert entered.wait(5)
        edit = pool.submit(app.test_client().put, "/api/video-associations/one",
                           headers=AUTH, json={"videoId": video})
        try:
            assert app.test_client().get("/api/slides").get_json()["slides"][0]["title"] == "Music"
            assert not edit.done()
        finally:
            resume.set()
        job.result()
        assert edit.result().status_code == 200
    slides = app.test_client().get("/api/slides").get_json()["slides"]
    assert [slide["type"] for slide in slides] == ["video", "event"]
    assert slides[1]["title"] == "New"
