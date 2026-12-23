"""Installed separately from application releases. Only fixed service operations run as root."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

STATE = Path("/var/lib/acw-releases")
ORIGINAL = Path("/opt/acw-screen-updater")
REPO = "https://github.com/3RLNDR/ACW-Screen-Updater.git"
BRANCH = "pi-local-service"


def run(*args):
    subprocess.run(args, check=True)


def as_pi(*args):
    run("runuser", "-u", "pi", "--", *args)


def slot(name):
    if name == "original":
        return ORIGINAL
    if name not in ("a", "b"):
        raise ValueError("Invalid slot")
    return STATE / name / "app"


def read(key):
    return (STATE / key).read_text().strip()


def save(key, value):
    temp = STATE / (key + ".tmp")
    temp.write_text(value + "\n")
    temp.replace(STATE / key)
    os.sync()


def serve(module):
    root = slot(read("active"))
    os.chdir(root)
    python = root / ".venv/bin/python"
    if root == ORIGINAL and not python.exists():
        python = Path("/usr/bin/python3")
    os.execl(python, str(python), "-m", "pi_display." + module)


def prepare(root, revision):
    # The slot's parent is root-owned. Only remove the inactive checkout.
    run("install", "-d", "-m", "755", root.parent)
    # Recreate the inactive app as pi, never execute repository code as root.
    run("rm", "-rf", "--", root)
    run("install", "-d", "-o", "pi", "-g", "pi", root)
    as_pi("git", "clone", "--depth=1", "--branch", BRANCH, REPO, root)
    head = subprocess.check_output(["runuser", "-u", "pi", "--", "git", "-C",
                                    root, "rev-parse", "HEAD"], text=True).strip()
    if head != revision:
        raise RuntimeError("Branch moved during download")
    as_pi("python3", "-m", "venv", root / ".venv")
    python = root / ".venv/bin/python"
    as_pi(python, "-m", "pip", "install", "--disable-pip-version-check",
          "-r", root / "requirements.txt")
    as_pi("env", "PYTHONPATH=" + str(root), python, "-m", "pytest",
          "-q", "-c", "/dev/null", root / "tests/test_web.py",
          root / "tests/test_offline_cache.py")
    as_pi("ln", "-sT", ORIGINAL / "public/cache", root / "public/cache")
    for module in ("fullscreen.js", "app.js", "themes.mjs", "feed.mjs", "slide-sequence.mjs"):
        as_pi("sh", "-c", 'node --input-type=module --check < "$1"', "check", root / "public" / module)


def snapshot(old, new):
    for path in ("data", "public/events.json", "public/slides.json"):
        if (new / path).is_symlink():
            raise RuntimeError("Unexpected release symlink")
    as_pi("cp", "-a", old / "data", new / "data")
    for name in ("events.json", "slides.json"):
        as_pi("cp", old / "public" / name, new / "public" / name)


def kiosk(action):
    uid = subprocess.check_output(["id", "-u", "pi"], text=True).strip()
    as_pi("env", "XDG_RUNTIME_DIR=/run/user/" + uid,
          "systemctl", "--user", action, "display-kiosk.service")


def check():
    for attempt in range(15):
        try:
            with urlopen("http://127.0.0.1:8080/api/slides", timeout=3) as response:
                slides = json.load(response)["slides"]
                if not any(item.get("type") == "event" and item.get("title") for item in slides):
                    raise ValueError("No slides")
            with urlopen("http://127.0.0.1:8080/fullscreen.html", timeout=3) as response:
                if b"fullscreen.js" not in response.read():
                    raise ValueError("Missing player")
            return
        except (OSError, ValueError, KeyError):
            if attempt == 14:
                raise
            time.sleep(2)


def restart():
    run("systemctl", "restart", "acw-display.service")
    check()
    kiosk("restart")
    time.sleep(8)
    kiosk("is-active")
    check()


def recover(boot=False):
    pending = STATE / "pending"
    if pending.exists():
        previous = read("pending")
        slot(previous)
        print("Restoring", previous, flush=True)
        save("active", previous)
        if not boot:
            restart()
        pending.unlink()
        os.sync()


def activate(old, new, revision):
    save("pending", old)
    try:
        run("systemctl", "stop", "acw-display.service")
        snapshot(slot(old), slot(new))
        save("active", new)
        restart()
        save("revision-" + new, revision)
        (STATE / "pending").unlink()
        os.sync()
    except BaseException:
        recover()
        raise


def update():
    recover()
    old = read("active")
    slot(old)
    revision = subprocess.check_output(
        ["runuser", "-u", "pi", "--", "git", "ls-remote", "--exit-code",
         REPO, "refs/heads/" + BRANCH], text=True, timeout=60).split()[0]
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise RuntimeError("Invalid GitHub revision")
    if old != "original" and revision == read("revision-" + old):
        print("Already running", revision)
        return
    new = "b" if old == "a" else "a"
    print("Preparing", revision, "in", new, flush=True)
    prepare(slot(new), revision)
    kiosk("is-active")
    check()
    activate(old, new, revision)
    print("Running", revision, flush=True)


if __name__ == "__main__":
    action = sys.argv[1]
    if action in ("web", "refresh"):
        serve(action)
    elif action == "boot":
        recover(boot=True)
    elif action == "recover":
        recover()
    elif action == "update":
        update()
    else:
        raise SystemExit("Unknown action")
