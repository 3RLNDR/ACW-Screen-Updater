import base64
import json
from pathlib import Path

import pytest

from pi_display import refresh, scraper
from pi_display.config import AppConfig

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/aXcAAAAASUVORK5CYII=")


def test_cached_image_used_without_network(tmp_path, monkeypatch):
    config = AppConfig.from_root(tmp_path)
    url = "https://example.org/art.png"
    path = config.image_dir / (scraper.get_sha1_hex(url) + ".png")
    path.parent.mkdir(parents=True)
    path.write_bytes(PNG)
    monkeypatch.setattr(scraper, "download_web_file", lambda *args: pytest.fail("network used"))
    assert scraper.save_image(config, url).endswith(path.name)


def test_display_artwork_cached_separately_from_thumbnail(tmp_path, monkeypatch):
    config = AppConfig.from_root(tmp_path)
    config.image_dir.mkdir(parents=True)
    base = "https://images.sunderlandculture.org.uk/uploads/2026/show.jpg"
    card = base + "?resize=520%2C400&gravity"
    large = base + "?fit=1920%2C1920"
    thumbnail = config.image_dir / (scraper.get_sha1_hex(card) + ".jpg")
    thumbnail.write_bytes(PNG)
    requests = []

    def download(url, path):
        requests.append(url)
        if len(requests) == 1:
            raise ValueError("incomplete download")
        path.write_bytes(PNG)

    monkeypatch.setattr(scraper, "download_web_file", download)
    assert scraper.save_image(config, card) == "cache/images/" + thumbnail.name
    upgraded = scraper.save_image(config, card)
    assert upgraded == "cache/images/" + scraper.get_sha1_hex(large) + ".jpg"
    assert scraper.save_image(config, base + "?resize=780%2C600") == upgraded
    assert requests == [large, large]
    assert thumbnail.read_bytes() == PNG


def test_only_venue_thumbnail_urls_are_changed():
    for url in ("https://example.org/uploads/show.jpg?resize=520%2C400",
                "https://images.sunderlandculture.org.uk/uploads/show.jpg"):
        assert scraper.display_image_url(url) == url


def test_bad_download_keeps_existing_file(tmp_path, monkeypatch):
    path = tmp_path / "image.png"
    path.write_bytes(PNG)

    def offline(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(scraper.requests, "get", offline)
    monkeypatch.setattr(scraper, "invoke_node_fetch", offline)
    with pytest.raises(OSError):
        scraper.download_web_file("https://example.org/image.png", path)
    assert path.read_bytes() == PNG
    assert list(tmp_path.iterdir()) == [path]


def test_refresh_keeps_previous_image_when_download_fails(tmp_path, monkeypatch):
    config = AppConfig.from_root(tmp_path)
    image = config.image_dir / "old.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(PNG)
    event = {"title": "Concert", "dateText": "01 Jan 2027", "link": "https://example.org/event"}
    (config.public_dir / "events.json").write_text(json.dumps({"items": [{**event, "imageLocal": "cache/images/old.png"}]}))
    monkeypatch.setattr(refresh, "scrape_events", lambda *args, **kwargs: [{**event, "imageLocal": None}])
    events, slides = refresh.refresh_site(tmp_path)
    assert events["items"][0]["imageLocal"] == "cache/images/old.png"
    assert slides["slides"][0]["imageLocal"] == "cache/images/old.png"


def test_failed_refresh_preserves_published_data(tmp_path, monkeypatch):
    public = tmp_path / "public"
    public.mkdir()
    (public / "events.json").write_text('{"items": []}')
    (public / "slides.json").write_text('{"slides": ["old"]}')

    def offline(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(refresh, "scrape_events", offline)
    with pytest.raises(OSError):
        refresh.refresh_site(tmp_path)
    assert (public / "slides.json").read_text() == '{"slides": ["old"]}'
