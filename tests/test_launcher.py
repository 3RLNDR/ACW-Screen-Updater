import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="Windows batch launcher")
def test_launcher_finds_server_from_another_directory(tmp_path):
    root = tmp_path / "Display with spaces"
    root.mkdir()
    launcher = shutil.copy("Run-Live-Display.bat", root)
    # Stand in for the server so this never opens a window or binds a fixed port.
    (root / "Start-AcwDisplay.ps1").write_text(
        'param([switch]$OpenBrowser)\n'
        'if (-not $OpenBrowser) { exit 2 }\n'
        'Set-Content -LiteralPath "started.txt" -Value "ready"\n'
    )
    subprocess.run([str(launcher)], cwd=tmp_path, check=True, timeout=15)
    assert (root / "started.txt").read_text().strip() == "ready"
