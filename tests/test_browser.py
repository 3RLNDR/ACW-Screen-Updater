"""Local browser checks. Install Playwright with Edge on Windows or Chromium on Linux."""
import json
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

import pytest

from pi_display import refresh
from pi_display.web import ThreadedWSGIServer, create_app

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as engine:
        browser = engine.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://**", lambda route: route.abort())
    yield page
    page.close()
    assert not errors


@pytest.fixture
def site(tmp_path, monkeypatch):
    public = tmp_path / "public"
    public.mkdir()
    for file in Path("public").iterdir():
        if file.suffix in {".html", ".css", ".js", ".mjs"} or file.name == "display-config.json":
            shutil.copy(file, public)
    monkeypatch.setenv("ACW_OPERATOR_TOKEN", "test-operator")
    events = [{"title": f"Concert {n}", "id": str(n)} for n in range(25)]
    monkeypatch.setattr(refresh, "scrape_events", lambda *a, **k: events)
    refresh.refresh_site(tmp_path)
    with make_server("127.0.0.1", 0, create_app(tmp_path), server_class=ThreadedWSGIServer) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


def test_dashboard_and_preview(page, site):
    page.goto(site)
    expect(page.locator(".event-title").first).to_have_text("Concert 0")
    expect(page.locator("#operatorToken")).to_be_visible()
    page.goto(site + "test-output.html?delay=5000")
    expect(page.locator("#slideTitle")).to_have_text("Wired")
    expect(page.locator("#slideTitle")).to_have_text("10CCLO", timeout=8000)


def test_operator_upload_and_playback(page, site):
    page.goto(site)
    page.locator("#operatorToken").fill("test-operator")
    # Record a short local clip so this exercises the browser's actual media decoder.
    page.evaluate("""async () => {
      const canvas = document.createElement("canvas");
      const ctx = canvas.getContext("2d");
      const recorder = new MediaRecorder(canvas.captureStream(10), {mimeType: "video/webm"});
      const ready = new Promise(resolve => recorder.ondataavailable = e => resolve(e.data));
      recorder.start();
      for (let i = 0; i < 15; i++) {
        ctx.fillRect(i, i, 10, 10);
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      recorder.stop();
      const transfer = new DataTransfer();
      transfer.items.add(new File([await ready], "show.webm", {type: "video/webm"}));
      document.querySelector("#videoUploadInput").files = transfer.files;
    }""")
    page.get_by_role("button", name="Upload video").click()
    expect(page.locator("#videoUploadStatus")).to_have_text("show.webm uploaded.")
    page.locator(".video-association-select").first.select_option(label="Show")
    expect(page.locator(".video-association-status").first).to_have_text("Video linked")
    page.add_init_script("""const interval = window.setInterval;
        window.setInterval = (fn, ms) => {
          if (ms === 300000) window.poll = fn;
          return interval(fn, ms);
        };""")
    page.goto(site + "fullscreen.html")
    page.wait_for_function("document.querySelector('#slideVideo').currentTime > 0", timeout=6000)
    page.evaluate("""async () => {
        const video = document.querySelector("#slideVideo");
        video.onemptied = () => window.interrupted = true;
        await window.poll();
    }""")
    assert page.evaluate("!window.interrupted && document.querySelector('#slideVideo').currentTime > 0")
    expect(page.locator("#slideTitle")).to_have_text("Concert 0")


def test_playlist_survives_poll_and_outage(page, site, tmp_path):
    page.clock.install()
    page.goto(site + "fullscreen.html?delay=30000")
    title = page.locator("#slideTitle")
    expect(title).to_have_text("Concert 0")
    for n in range(1, 25):
        if n in {10, 20}:
            with page.expect_response("**/api/slides?*"):
                page.clock.fast_forward(30000)
        else:
            page.clock.fast_forward(30000)
        expect(title).to_have_text(f"Concert {n}")
    path = tmp_path / "public" / "slides.json"
    path.unlink()
    with page.expect_response("**/api/slides?*"):
        page.clock.fast_forward(300000)
    expect(title).to_have_text("Concert 0")
    page.reload()
    expect(title).to_have_text("Event listings temporarily unavailable")
    path.write_text(json.dumps({"slides": [{"type": "event", "title": "Class", "isClass": True}]}))
    page.clock.fast_forward(300000)
    expect(title).to_have_text("No events to show")
    page.goto(site + "fullscreen.html?includeClasses=true")
    expect(title).to_have_text("Class")


def test_static_subdirectory(page, site, tmp_path):
    public = tmp_path / "public"
    folder = public / "pages"
    folder.mkdir()
    for file in public.iterdir():
        if file.is_file() and file.name != "slides.json":
            shutil.copy(file, folder)
    page.goto(site + "pages/index.html")
    expect(page.locator(".event-title").first).to_have_text("Concert 0")
    expect(page.locator(".video-admin")).to_be_hidden()
    page.goto(site + "pages/fullscreen.html")
    expect(page.locator("#slideTitle")).to_have_text("Concert 0")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows server")
def test_windows_server(page, site, tmp_path):
    # Isolate logs and replace the external scrape with an in-memory fixture.
    script = Path("Start-AcwDisplay.ps1").read_text(encoding="utf-8")
    fixture = """function Get-LiveEvents {
      return @{ GeneratedAt = (Get-Date); LastError = $null;
                Items = @(@{title = 'Local show'; isClass = $false}) }
    }
    """
    path = tmp_path / "Start-AcwDisplay.ps1"
    path.write_text(script.replace("$listener = [System.Net", fixture + "$listener = [System.Net"),
                    encoding="utf-8-sig")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                "-File", str(path), "-Port", str(port)])
    try:
        for _ in range(100):
            assert process.poll() is None
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        url = f"http://127.0.0.1:{port}/"
        page.goto(url)
        expect(page.locator(".event-title")).to_have_text("Local show")
        expect(page.locator(".video-admin")).to_be_hidden()
        page.goto(url + "fullscreen.html")
        expect(page.locator("#slideTitle")).to_have_text("Local show")
    finally:
        process.terminate()
        process.wait(timeout=5)
