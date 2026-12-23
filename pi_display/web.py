from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import shutil
import tempfile
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

from werkzeug.exceptions import HTTPException, RequestedRangeNotSatisfiable
from werkzeug.test import Client
from werkzeug.utils import secure_filename, send_file
from werkzeug.wrappers import Request, Response

from pi_display.config import AppConfig
from pi_display.database import DisplayDatabase
from pi_display.publisher import build_output_payloads
from pi_display.refresh import write_json_atomic

MAX_UPLOAD = 256 * 1024 * 1024
DISK_RESERVE = 128 * 1024 * 1024


def json_response(payload, status=200):
    return Response(json.dumps(payload), status=status, mimetype="application/json")


def error(message, status):
    return json_response({"error": message}, status)


def read_payload(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def republish_slides_from_current_events(config, database):
    with database.publication_lock():
        events = read_payload(config.public_dir / "events.json")
        _, slides = build_output_payloads(
            events["items"],
            videos=database.get_video_map(),
            associations=database.list_event_video_map(),
            include_classes=events.get("includeClasses", True),
        )
        write_json_atomic(config.public_dir / "slides.json", slides)
        return slides


def matches_video(file, suffix):
    header = file.stream.read(4096)
    file.stream.seek(0)
    if suffix == ".mp4":
        return file.mimetype == "video/mp4" and header[4:8] == b"ftyp"
    if suffix == ".webm":
        return (file.mimetype == "video/webm" and header.startswith(b"\x1aE\xdf\xa3")
                and b"webm" in header)
    return (suffix in {".ogg", ".ogv"} and file.mimetype == "video/ogg"
            and header.startswith(b"OggS") and b"theora" in header)


class DisplayApp:
    def __init__(self, config, database, token):
        self.config = config
        self.database = database
        self.token = token

    def test_client(self):
        return Client(self)

    def __call__(self, environ, start_response):
        environ["wsgi.multithread"] = True
        with Request(environ) as request:
            try:
                response = self.dispatch(request)
            except HTTPException as exc:
                response = error(exc.description, exc.code)
                if isinstance(exc, RequestedRangeNotSatisfiable):
                    response.headers["Content-Range"] = f"bytes */{exc.length}"
            except Exception:
                logging.exception("Display request failed")
                response = error("Display request failed", 500)
            response.headers["X-Content-Type-Options"] = "nosniff"
            return response(environ, start_response)

    def dispatch(self, request):
        path = request.path
        public = self.config.public_dir
        if request.method not in {"GET", "HEAD"}:
            supplied = request.headers.get("Authorization", "")
            if not self.token or not hmac.compare_digest(
                supplied.encode(), f"Bearer {self.token}".encode()
            ):
                return error("Invalid or missing operator token", 403)
            if not (public / "events.json").is_file():
                return error("Refresh the event listings first", 503)
            if path == "/api/videos" and request.method == "POST":
                return self.upload(request)
            prefix = "/api/video-associations/"
            if path.startswith(prefix) and request.method in {"PUT", "DELETE"}:
                return self.associate(request, path[len(prefix):])
            return error("Method not allowed", 405)

        if path == "/display-config.json":
            return json_response({"mode": "slides", "videoAdmin": bool(self.token)})
        if path in {"/api/events", "/api/slides"}:
            source = public / ("events.json" if path == "/api/events" else "slides.json")
            if not source.exists():
                return error("Display has not been refreshed", 503)
            payload = read_payload(source)
            if path == "/api/events" and request.args.get("includeClasses") == "false":
                items = [item for item in payload["items"] if not item.get("isClass")]
                payload.update(items=items, total=len(items), includeClasses=False)
            return json_response(payload)
        if path == "/api/videos":
            return json_response({"items": self.database.list_videos()})
        if path == "/api/video-associations":
            return json_response({"items": self.database.list_event_video_map()})

        relative = path.lstrip("/") or "index.html"
        # On managed Pis the media cache is shared between releases.
        base = public
        if relative.startswith("cache/"):
            base = (public / "cache").resolve()
            relative = relative[len("cache/"):]
        target = (base / relative).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            return error("Not found", 404)
        mime = "text/javascript" if target.suffix in {".js", ".mjs"} else None
        return send_file(target, request.environ, mimetype=mime, conditional=True)

    def publish(self, result, status=200):
        slides = republish_slides_from_current_events(self.config, self.database)
        return json_response(dict(result, slidesUpdated=True, slideTotal=slides["total"]), status)

    def associate(self, request, event_id):
        request.max_content_length = 4096
        if not event_id or "/" in event_id:
            return error("Invalid event ID", 400)
        if request.method == "DELETE":
            self.database.clear_event_video(event_id)
            return self.publish({"eventId": event_id, "cleared": True})
        payload = request.get_json()
        video_id = payload.get("videoId") if isinstance(payload, dict) else None
        if not isinstance(video_id, str) or video_id not in self.database.get_video_map():
            return error("Unknown video", 400)
        events = read_payload(self.config.public_dir / "events.json")
        if not any(item.get("id") == event_id for item in events["items"]):
            return error("Unknown event", 400)
        self.database.set_event_video(event_id=event_id, video_id=video_id)
        return self.publish({"eventId": event_id, "videoId": video_id})

    def upload(self, request):
        request.max_content_length = MAX_UPLOAD
        request.max_form_parts = 1
        size = request.content_length
        if not size:
            return error("Upload length required", 411)
        if size > MAX_UPLOAD:
            return error("Upload exceeds 256 MiB", 413)
        # Werkzeug spools multipart files to disk. Allow for both spool and final copy.
        if shutil.disk_usage(self.config.video_dir).free < 2 * size + DISK_RESERVE:
            return error("Insufficient space for this video", 507)
        file = request.files.get("file")
        if not file or not file.filename:
            return error("A video is required", 400)
        filename = Path(secure_filename(file.filename))
        suffix = filename.suffix.lower()
        if not matches_video(file, suffix):
            return error("Choose an MP4, WebM or Ogg Theora video", 415)

        digest = hashlib.sha256()
        output = tempfile.NamedTemporaryFile(dir=self.config.data_dir, delete=False)
        temporary = Path(output.name)
        try:
            with output:
                while chunk := file.stream.read(128 * 1024):
                    digest.update(chunk)
                    output.write(chunk)
            key = digest.hexdigest()[:24]
            stored_name = f"{filename.stem[:80]}-{key}{suffix}"
            temporary.replace(self.config.video_dir / stored_name)
        finally:
            temporary.unlink(missing_ok=True)

        video_id = f"video-{key}"
        src = f"./cache/videos/{stored_name}"
        self.database.save_video(
            video_id=video_id, title=filename.stem.replace("-", " ").replace("_", " ").title(),
            filename=stored_name, storage_path=src, mime_type=file.mimetype, duration_seconds=None,
        )
        return self.publish({"video": {"id": video_id, "src": src, "title": filename.stem}}, 201)


def create_app(root_dir: Path | str) -> DisplayApp:
    config = AppConfig.from_root(Path(root_dir).resolve())
    for directory in (config.video_dir, config.image_dir, config.qr_dir, config.data_dir):
        directory.mkdir(parents=True, exist_ok=True)
    database = DisplayDatabase(config.database_path)
    database.initialize()
    return DisplayApp(config, database, os.getenv("ACW_OPERATOR_TOKEN", "").strip())


class ThreadedWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(30)
        return connection, address


def main() -> None:
    app = create_app(Path.cwd())
    host = os.getenv("ACW_BIND", "127.0.0.1")
    with make_server(host, 8080, app, server_class=ThreadedWSGIServer) as server:
        print(f"Serving ACW display on http://{host}:8080")
        server.serve_forever()


if __name__ == "__main__":
    main()
