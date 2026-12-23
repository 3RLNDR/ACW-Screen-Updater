# ACW Screen Updater

ACW Screen Updater turns [Arts Centre Washington listings](https://www.sunderlandculture.org.uk/arts-centre-washington/whats-on/) into a rotating venue display. Staff use the dashboard to review events, choose a theme and link promo videos. The fullscreen page plays each linked video before the event's booking slide.

**Use the Python service for the venue screen.** It runs on a Raspberry Pi or a development machine and supplies both the event list and the slideshow. The Windows PowerShell server and static site build event-only slides in the browser. All three options support the dashboard and fullscreen view.

## Run the display

Start in the repository root. The Python commands use the current directory to locate the site and database. Use Python 3.12, a modern browser and an internet connection for the first refresh. Node.js provides a [fallback downloader](scripts/fetch-url.mjs) if the primary request fails.

The Python service listens on `127.0.0.1:8080` by default and starts read-only. For promo videos, set an [operator token](#link-a-promo-video) before starting the web service. To allow other devices to reach the display, set `ACW_BIND` to the appropriate local interface address. Use an HTTPS proxy for remote administration. The built-in HTTP server does not encrypt the token.

### Raspberry Pi or Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pi_display.refresh
.venv/bin/python -m pi_display.web
```

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pi_display.refresh
.\.venv\Scripts\python.exe -m pi_display.web
```

Leave the server running. Open the [dashboard](http://localhost:8080/) on the host, check **Last refreshed** and compare a few event dates with the listings. Then open the [fullscreen display](http://localhost:8080/fullscreen.html) and confirm that the same events rotate. Stop the foreground server with Ctrl+C.

If a poll fails, the running player keeps the last playlist in memory. If the first request fails, it shows **Event listings temporarily unavailable**. A successful feed with no visible events shows **No events to show**. The player checks again every five minutes. Only the [preview page](TEST-VIEWING.md) uses sample listings.

## Operate the screen

### Refresh listings

Both pages check for updates every five minutes. The player keeps its position when the current slide is still present. **Refresh now** on the Python dashboard reloads published data. To fetch new listings, run the `pi_display.refresh` command above in another terminal or use the Pi timer below.

[The refresh job](pi_display/refresh.py) fetches event details, caches artwork and booking QR codes, and publishes two files. If the scrape returns no events, the job fails and leaves the previous files in place. It can also reuse valid cached artwork and QR codes for matching events.

For Sunderland Culture listing thumbnails, the Python refresh requests the same artwork at its original aspect ratio, up to 1920 pixels on the longest side. It caches that version separately and falls back to the listing thumbnail if the larger image is unavailable. The fullscreen player still crops the artwork to fill the panel.

| File | Contents | Local endpoint |
| --- | --- | --- |
| `public/events.json` | Event records in `items`, source URL, fetch time and total | [/api/events](http://localhost:8080/api/events) |
| `public/slides.json` | Ordered event and video entries in `slides`, publication time and total | [/api/slides](http://localhost:8080/api/slides) |

Use the event timestamp to check listing freshness. Editing videos can update the slide timestamp without fetching new events.

### Link a promo video

Set `ACW_OPERATOR_TOKEN` to a random secret in the server environment. The following commands generate one for the current terminal session. Keep the printed value private and start the web service in the same terminal.

**Linux**

```bash
export ACW_OPERATOR_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
printf '%s\n' "$ACW_OPERATOR_TOKEN"
.venv/bin/python -m pi_display.web
```

**Windows PowerShell**

```powershell
$env:ACW_OPERATOR_TOKEN = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:ACW_OPERATOR_TOKEN
.\.venv\Scripts\python.exe -m pi_display.web
```

1. Enter the token under **Promo videos** on the dashboard. The page keeps it in the password field until you clear it or reload. Choose an MP4, WebM or Ogg Theora file and click **Upload video**. The limit is 256 MiB including the upload form. The server checks the filename extension, media type, container signature and available disk space. Confirm codec support on the kiosk.
2. Find the event and select the uploaded video from its dropdown. The change saves immediately. Look for **Video linked**.
3. Reload fullscreen to see the new sequence immediately, or wait for the next five-minute check. Verify playback on the actual display device.
4. To unlink a video, choose **No linked video**. This keeps the uploaded file in the library.

Back up `data/acw-display.sqlite3` and `public/cache/videos/` together. SQLite holds the library metadata and event associations. The video files live separately on disk. The refresh job can rebuild the image and QR caches under `public/cache/`.

### Adjust the display

For example, [show classes in the midnight theme for 20 seconds per event](http://localhost:8080/fullscreen.html?includeClasses=true&theme=midnight&delay=20000).

| Option | Applies to | Behaviour |
| --- | --- | --- |
| `includeClasses=true` or `false` | Both | Fullscreen excludes classes by default. The dashboard includes them initially, then prefers its saved toggle. |
| `theme=acw` | Both | Choose `acw` (ACW Identity, the default), `heritage`, `midnight`, `evergreen` or `spotlight`. The browser remembers the theme. |
| `delay=20000` | Fullscreen | Event duration in milliseconds. ACW Identity defaults to 20 seconds and other themes to 15 seconds. The minimum is 5 seconds. |
| `view=list` or `card` | Dashboard | Choose a list or cards. The initial view is cards. |
| `showImages=true` | Dashboard | Allow remote images when available. |

## Run unattended on a Raspberry Pi

The [systemd units](systemd/) assume the checkout is at `/opt/acw-screen-updater`, the virtual environment is in `.venv` and the service account and group are both `pi`. Adjust both service files for your installation. The account needs write access to `public/` and `data/`.

For video management, put `ACW_OPERATOR_TOKEN=your-random-secret` in a root-owned `/etc/acw-display.env` with permissions `0600`. Replace the placeholder with your generated value. Optionally set `ACW_BIND` on a separate line. Restart `acw-display.service` after changing this file. Without a token, the dashboard hides video controls and the server rejects edits. Existing linked videos still play.

Complete the Linux setup and first refresh above, then stop the foreground server to free port 8080. From the project root, run the following commands.

```bash
sudo cp systemd/acw-display.service systemd/acw-refresh.service systemd/acw-refresh.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now acw-display.service acw-refresh.timer
systemctl status acw-display.service
systemctl list-timers acw-refresh.timer
```

The timer runs daily at **06:00 UTC** and catches up after a missed run. To refresh immediately and inspect the result, run the following.

```bash
sudo systemctl start acw-refresh.service
journalctl -u acw-refresh.service -n 50 --no-pager
```

The service hosts the pages. To pin the venue screen to ACW Identity, use `"http://127.0.0.1:8080/fullscreen.html?includeClasses=false&theme=acw"` as the quoted Chromium URL in the kiosk launcher. A theme in the launcher overrides the dashboard selection. The logos and Montserrat are served locally from `public/brand/`.

ACW Identity shows a purple Free event label for free events except exhibitions. The Limited tickets label is charcoal. Sold out takes priority and removes the booking QR code. When a QR image is unavailable, the venue address remains visible.

For browser startup and kiosk configuration, see the [Pi kiosk setup guide](public/guides/acw-pi-kiosk-setup-guide.pdf).

### Overnight software updates on displaypi

Push reviewed releases to `pi-local-service`. At 03:15 UK time the Pi checks the public GitHub branch. A missed run waits until the next night. The separate listings timer still runs at 06:00 UTC.

The one-time installer is specific to the existing `displaypi` installation with a `pi` account, Python virtual environment, Git, Node and the user service `display-kiosk.service`. Run `sudo bash scripts/install-acw-update.sh` from a trusted checkout. It keeps the venue's LAN binding. Set `ACW_BIND` and `ACW_OPERATOR_TOKEN` in `/etc/acw-display.env` as described above to override the binding and enable video uploads. The installed updater itself only changes when the installer is rerun.

The updater builds an isolated checkout and virtual environment, runs web and offline cache tests and checks JavaScript syntax. It copies the database and feeds while the server is stopped. Releases share the original media cache. The original installation stays in `/opt/acw-screen-updater`. The active slot is recorded in `/var/lib/acw-releases/active` and the two release directories are `a/app` and `b/app` beneath that directory's parent.

If startup, slide data, player HTML or kiosk service checks fail during activation, the previous slot is restarted. If power fails before confirmation, boot recovery selects the previous slot. These checks cannot detect every visual defect or faults that develop after confirmation.

```bash
systemctl list-timers acw-update.timer
journalctl -u acw-update.service -n 60 --no-pager
sudo systemctl start acw-update.service  # check now, may restart the screen
sudo systemctl disable --now acw-update.timer  # pause future deployments
```

## Other ways to run the project

The [dashboard](public/app.js) and [fullscreen player](public/fullscreen.js) read [display-config.json](public/display-config.json) relative to the page. Python serves mode `slides` with both APIs, PowerShell serves mode `events` with the event API, and plain file servers serve mode `static` with `events.json`. No hostname configuration is needed. Serve the pages over HTTP so the browser can load their JavaScript modules.

### Windows event server

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-AcwDisplay.ps1 -Port 8080 -RefreshMinutes 15
```

The [PowerShell server](Start-AcwDisplay.ps1) fetches listings on demand, caches them in memory and logs to `server.log`. Check [/api/events](http://localhost:8080/api/events) and then [/health](http://localhost:8080/health). It supports GET only. Double-click [Run-Live-Display.bat](Run-Live-Display.bat) to start it and open the dashboard once the listener is ready. Stop the Python server first if it is using the same port.

### Static data and GitHub Pages

Run `./scripts/Generate-StaticEvents.ps1` in PowerShell to regenerate `public/events.json` and cached artwork. This overwrites the event file shared with the Python service. Run the Python refresh again before returning to the venue display.

The [Pages workflow](.github/workflows/deploy-pages.yml) runs on pushes to `main`, manual dispatch and daily at 06:00 UTC. Select **GitHub Actions** as the Pages source in repository settings. The workflow publishes `public/` after generating events. The browser converts events into slides without a separate slide file.

To try the static build locally, run `python -m http.server 8000 --bind 127.0.0.1 --directory public`. Open the [dashboard](http://127.0.0.1:8000/) or [fullscreen display](http://127.0.0.1:8000/fullscreen.html). Check the refresh date because the tracked event snapshot may be outdated.

## Development checks

With the virtual environment active and Node.js installed, run both suites from the project root. The commands below were checked with Python 3.12 and Node.js 24.

```sh
python -m pytest -q
node --test tests/*.test.mjs
```

[Pull request checks](.github/workflows/tests.yml) include browser tests. Install `playwright==1.66.1` with pip to include them locally. They use Edge on Windows and require `python -m playwright install chromium` on Linux. Without Playwright, pytest skips the browser module.

For layout checks, follow [the preview instructions](TEST-VIEWING.md). The [backup server](backup-local-server/) is a historical reference.
