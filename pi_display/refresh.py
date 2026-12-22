from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from pi_display.config import AppConfig
from pi_display.database import DisplayDatabase
from pi_display.publisher import build_output_payloads
from pi_display.scraper import scrape_events, valid_image_file


def read_previous_events(public_dir: Path) -> list[dict]:
    try:
        payload = json.loads((public_dir / "events.json").read_text(encoding="utf-8"))
        return [item for item in payload.get("items", []) if isinstance(item, dict)]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def restore_cached_assets(events: list[dict], previous: list[dict], public_dir: Path) -> None:
    by_link = {item["link"]: item for item in previous if item.get("link")}
    by_title_date = {(item.get("title"), item.get("dateText")): item for item in previous}
    for event in events:
        old = by_link.get(event.get("link")) or by_title_date.get((event.get("title"), event.get("dateText")))
        if not old:
            continue
        for field, directory in (("imageLocal", "images"), ("qrLocal", "qr")):
            if event.get(field) or not old.get(field):
                continue
            relative = old[field]
            if not isinstance(relative, str):
                continue
            candidate = (public_dir / relative).resolve()
            cache_dir = (public_dir / "cache" / directory).resolve()
            if candidate.is_relative_to(cache_dir) and valid_image_file(candidate):
                event[field] = relative


def write_json_atomic(path: Path, payload: dict) -> None:
    descriptor, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2)
        temporary.chmod(0o644)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def refresh_site(root_dir: Path | str) -> tuple[dict, dict]:
    config = AppConfig.from_root(Path(root_dir))
    for directory in (config.public_dir, config.video_dir, config.image_dir, config.qr_dir, config.data_dir):
        directory.mkdir(parents=True, exist_ok=True)

    database = DisplayDatabase(config.database_path)
    database.initialize()
    previous = read_previous_events(config.public_dir)
    events = scrape_events(config, include_classes=True)
    if not events:
        raise RuntimeError("No events found; keeping the last published display")
    restore_cached_assets(events, previous, config.public_dir)
    with database.publication_lock():
        videos = database.get_video_map()
        associations = database.list_event_video_map()

        events_payload, slides_payload = build_output_payloads(
            events,
            videos=videos,
            associations=associations,
            include_classes=True,
        )

        write_json_atomic(config.public_dir / "events.json", events_payload)
        write_json_atomic(config.public_dir / "slides.json", slides_payload)
    return events_payload, slides_payload


def main() -> None:
    refresh_site(Path.cwd())


if __name__ == "__main__":
    main()
