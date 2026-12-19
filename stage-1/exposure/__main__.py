"""The service's entry point: `python -m exposure`.

The port comes from `PORT`, the place the state is kept from `EXPOSURE_STATE_DIR`.
"""
from __future__ import annotations

import os

from .server import serve


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    folder = os.environ.get("EXPOSURE_STATE_DIR", "/data")
    os.makedirs(folder, exist_ok=True)
    serve(port, os.path.join(folder, "state.json"))


if __name__ == "__main__":
    main()
