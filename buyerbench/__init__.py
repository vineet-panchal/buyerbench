"""BuyerBench: can AI buying assistants follow a retailer's brief?"""
import os
from pathlib import Path


def load_env(path: str = ".env") -> None:
    """Load KEY=value lines from .env into the environment (without overriding non-empty values)."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip().removeprefix("export ").strip(), v.strip().strip('"').strip("'")
        if v and not os.environ.get(k):
            os.environ[k] = v


load_env()
