"""Write the standalone README diagram assets: python3 -m dg.assets OUTPUT_DIR."""

import sys
from pathlib import Path

from . import standalone

ASSETS = {
    "architecture.svg": ("en", "light"),
    "architecture-dark.svg": ("en", "dark"),
    "architecture.ko.svg": ("ko", "light"),
    "architecture-dark.ko.svg": ("ko", "dark"),
}


def write(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name, (lang, theme) in ASSETS.items():
        (directory / name).write_text(standalone("readme_architecture", lang, theme) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write(sys.argv[1] if len(sys.argv) > 1 else ".")
