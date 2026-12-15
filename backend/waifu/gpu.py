"""NVIDIA GPU memory, read with nvidia-smi (comes with the driver). Used to decide what else fits next to the LLM."""
from __future__ import annotations

import logging
import subprocess
import sys

log = logging.getLogger("waifu.gpu")


def memory() -> dict | None:
    """{'name', 'total', 'used', 'free'} in MiB for the first NVIDIA GPU, or None when there's none."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=6,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0).stdout
        name, total, used, free = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        return {"name": name, "total": int(total), "used": int(used), "free": int(free)}
    except Exception as exc:
        log.debug("nvidia-smi unavailable: %s", exc)
        return None
