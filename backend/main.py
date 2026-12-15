"""Entry point: python backend/main.py"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from waifu.config import BACKEND_HOST, BACKEND_PORT, LOG_DIR, ensure_dirs  # noqa: E402


def setup_logging() -> None:
    ensure_dirs()
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fh = logging.handlers.RotatingFileHandler(LOG_DIR / "backend.log", maxBytes=2_000_000, backupCount=3,
                                              encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def main() -> None:
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_OFFLINE", "0")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    setup_logging()
    import atexit

    import uvicorn

    from waifu.config import DATA_DIR
    from waifu.server import create_app

    pid_file = DATA_DIR / "backend.pid"
    pid_file.write_text(str(os.getpid()))
    atexit.register(lambda: pid_file.unlink(missing_ok=True))

    # When started by the desktop app, exit if the app goes away (crash or kill)
    if "--parent-pid" in sys.argv:
        import threading
        import time

        import psutil

        parent = int(sys.argv[sys.argv.index("--parent-pid") + 1])

        def watchdog() -> None:
            while True:
                time.sleep(2)
                if not psutil.pid_exists(parent):
                    logging.getLogger("waifu").warning("Desktop app is gone; shutting down")
                    pid_file.unlink(missing_ok=True)
                    os._exit(0)

        threading.Thread(target=watchdog, daemon=True, name="parent-watchdog").start()

    port = int(os.environ.get("WAIFU_PORT", BACKEND_PORT))
    uvicorn.run(create_app(), host=BACKEND_HOST, port=port, log_level="warning", ws_max_size=8 * 1024 * 1024)


if __name__ == "__main__":
    main()
