"""Surface startup failures even when launched without a console."""
import ctypes
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent
log = root / "startup.log"
try:
    with log.open("w", encoding="utf-8") as output:
        result = subprocess.run(
            [str(Path(sys.executable).with_name("python.exe")), "-X", "utf8",
             "-X", "faulthandler", str(root / "tray.py")],
            stdout=output, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    if result.returncode:
        message = "Подробности в локальном журнале startup.log"
        ctypes.windll.user32.MessageBoxW(
            None, f"Код {result.returncode}\n{message}", "Pink Power Monitor", 16)
except OSError as error:
    ctypes.windll.user32.MessageBoxW(None, str(error), "Pink Power Monitor", 16)
