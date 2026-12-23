"""Local browser checks. Install Playwright with Edge on Windows or Chromium on Linux."""
import json
import re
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
    shutil.copytree("public/brand", public / "brand")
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


def test_cursor_ignores_keepalive_and_wakes_on_mouse_movement(page, site):
    page.clock.install()
    page.goto(site + "fullscreen.html?theme=acw")
    screen = page.locator(".fullscreen-screen")
    expect(screen).to_have_css("cursor", "auto")
    page.clock.fast_forward(5000)
    expect(screen).to_have_css("cursor", "none")
    page.evaluate("window.dispatchEvent(new MouseEvent('mousemove', {movementX: 4}))")
    expect(screen).to_have_css("cursor", "none")
    page.mouse.move(100, 100)
    page.mouse.move(120, 100)
    expect(screen).to_have_css("cursor", "auto")
    page.clock.fast_forward(5000)
    expect(screen).to_have_css("cursor", "none")


def test_dashboard_and_preview(page, site):
    page.goto(site)
    expect(page.locator(".event-title").first).to_have_text("Concert 0")
    expect(page.locator("#operatorToken")).to_be_visible()
    page.goto(site + "test-output.html?delay=5000")
    expect(page.locator("#slideTitle")).to_have_text("Wired")
    expect(page.locator("#slideTitle")).to_have_text("10CCLO", timeout=8000)


def test_acw_identity(page, site, tmp_path):
    page.goto(site)
    expect(page.locator('[data-theme="acw"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#fullscreenLink")).to_have_attribute(
        "href", re.compile("theme=acw"))
    event = {"type": "event", "title": "Summer Craft & Makers Fair",
             "dateText": "18 Jul 2026", "startTime": "10am",
             "link": site, "qrLocal": "brand/acw.svg"}
    slides = [
        dict(event, id="free", status="Free | Limited Availability", cost="Free"),
        dict(event, id="gallery", category="Exhibitions", cost="Free"),
        dict(event, id="sold", status="Free | Sold Out", category="Exhibitions",
             meta=["23 Dec 2026 - 16 Jan 2027"]),
        dict(event, id="paid", cost="£12", qrLocal="missing.png",
             title="A Good Company of Musick: Royal Northern Sinfonia with Ben Lunn",
             meta=["First Friday of the month, 1pm-4pm"]),
    ]
    (tmp_path / "public" / "slides.json").write_text(json.dumps({"slides": slides}))
    page.clock.install()
    page.goto(site + "fullscreen.html?delay=15000")
    expect(page.locator("#slideTitle")).to_have_text(event["title"])
    expect(page.locator(".acw-badges span")).to_have_text("Free event")
    expect(page.locator(".acw-badges span")).to_be_visible()
    expect(page.locator("#slideAvailability")).to_have_text("Limited tickets")
    expect(page.locator("#slideDate")).to_have_text("Saturday 18 July, 10am")
    expect(page.locator(".fullscreen-label")).to_have_text("Scan for details")
    expect(page.locator("#slideCounter")).to_have_text("1 / 4")
    expect(page.locator("#slideProgress")).to_be_visible()
    assert page.evaluate("document.fonts.load('700 32px Montserrat').then(f => f.length > 0)")
    page.clock.fast_forward(15000)
    expect(page.locator("#slideCounter")).to_have_text("2 / 4")
    expect(page.locator(".acw-badges span")).to_be_hidden()
    expect(page.locator(".fullscreen-label")).to_have_text("Scan for details")
    page.clock.fast_forward(15000)
    expect(page.locator("#slideAvailability")).to_have_text("Sold Out")
    expect(page.locator("#slideDate")).to_have_text("23 Dec 2026 - 16 Jan 2027")
    expect(page.locator("#slideDateNote")).to_be_hidden()
    expect(page.locator(".acw-badges span")).to_be_hidden()
    expect(page.locator("#slideQrImage")).to_be_hidden()
    expect(page.locator(".fullscreen-label")).to_have_text("Explore more events")
    page.clock.fast_forward(15000)
    expect(page.locator("#slideCounter")).to_have_text("4 / 4")
    expect(page.locator("#slideDate")).to_have_text("First Friday of the month, 1pm-4pm")
    expect(page.locator(".fullscreen-label")).to_have_text("Find out more")
    expect(page.locator("#slideDetails")).to_have_text("£12")
    for width, height in [(1920, 1080), (1024, 576), (720, 1280)]:
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_function("""() => {
          const copy = document.querySelector('.fullscreen-copy');
          return copy.scrollHeight <= copy.clientHeight && copy.scrollWidth <= copy.clientWidth;
        }""", timeout=2500)
    page.goto(site + "fullscreen.html?theme=heritage")
    expect(page.locator(".fullscreen-venue")).to_be_visible()
    page.goto(site)
    expect(page.locator('[data-theme="heritage"]')).to_have_attribute("aria-pressed", "true")


def test_acw_title_shrinks_and_recovers(page, site, tmp_path):
    page.set_viewport_size({"width": 1920, "height": 1080})
    titles = ["Ghosts", "A Good Company of Musick: Royal Northern Sinfonia with Ben Lunn",
              "Ghosts"]
    slides = [dict(type="event", id=str(i), title=title, status="Limited Availability",
                   dateText="18 Jul 2026", startTime="10am", cost="£12",
                   link=site, qrLocal="brand/acw.svg") for i, title in enumerate(titles)]
    (tmp_path / "public" / "slides.json").write_text(json.dumps({"slides": slides}))
    page.clock.install()
    page.goto(site + "fullscreen.html?theme=acw")
    sizes = []
    for i, title in enumerate(titles):
        if i:
            page.clock.fast_forward(16000)
            expect(page.locator("#slideTitle")).to_have_text(titles[i - 1])
            page.clock.fast_forward(4000)
        expect(page.locator("#slideTitle")).to_have_text(title)
        expect(page.locator("#slideQrImage")).to_be_visible()
        page.evaluate("document.fonts.ready")
        page.clock.run_for(50)
        sizes.append(page.locator("#slideTitle").evaluate("e => parseFloat(getComputedStyle(e).fontSize)"))
        assert page.locator(".fullscreen-copy").evaluate("""e =>
            e.scrollHeight <= e.clientHeight && e.scrollWidth <= e.clientWidth &&
            e.getBoundingClientRect().bottom <= document.querySelector('#slideQrPanel').getBoundingClientRect().top
        """)
    assert sizes[0] == sizes[2] <= 81
    assert 50 <= sizes[1] < sizes[0]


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
