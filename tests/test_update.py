import pytest

from scripts import acw_update as updater


@pytest.fixture
def deployment(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "STATE", tmp_path)
    monkeypatch.setattr(updater.os, "sync", lambda: None, raising=False)
    monkeypatch.setattr(updater, "run", lambda *args: None)
    monkeypatch.setattr(updater.subprocess, "check_output", lambda *a, **kw: "a" * 40)
    monkeypatch.setattr(updater, "prepare", lambda *args: None)
    monkeypatch.setattr(updater, "snapshot", lambda *args: None)
    monkeypatch.setattr(updater, "kiosk", lambda *args: None)
    monkeypatch.setattr(updater, "check", lambda: None)
    monkeypatch.setattr(updater.time, "sleep", lambda seconds: None)
    updater.save("active", "original")
    return tmp_path


def test_activate_then_skip_unchanged(deployment, monkeypatch):
    updater.update()
    assert updater.read("active") == "a"
    assert not (deployment / "pending").exists()
    monkeypatch.setattr(updater, "prepare", lambda *args: pytest.fail("Unexpected download"))
    updater.update()


def test_failed_download_leaves_display_running(deployment, monkeypatch):
    def offline(*args):
        raise OSError("Offline")

    monkeypatch.setattr(updater, "prepare", offline)
    monkeypatch.setattr(updater, "run", lambda *args: pytest.fail("Unexpected service stop"))
    with pytest.raises(OSError):
        updater.update()
    assert updater.read("active") == "original"


def test_failed_health_check_restarts_previous_release(deployment, monkeypatch):
    calls = []

    def check():
        calls.append(updater.read("active"))
        if calls[-1] == "b":
            raise RuntimeError("Broken release")

    monkeypatch.setattr(updater, "check", check)
    updater.save("active", "a")
    updater.save("revision-a", "1" * 40)
    with pytest.raises(RuntimeError):
        updater.update()
    assert calls == ["a", "b", "a", "a"]
    assert updater.read("active") == "a"
    assert not (deployment / "pending").exists()


def test_power_loss_before_confirmation(deployment, monkeypatch):
    updater.save("pending", "original")
    updater.save("active", "a")
    monkeypatch.setattr(updater, "restart", lambda: pytest.fail("Boot starts services separately"))
    updater.recover(boot=True)
    assert updater.read("active") == "original"
    assert not (deployment / "pending").exists()
