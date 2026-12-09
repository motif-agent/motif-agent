import sys
from pathlib import Path

from . import standalone

README_ASSETS = Path(__file__).resolve().parents[3] / ".github/assets"
ASSETS = {
    "architecture.svg": ("en", "light"),
    "architecture-dark.svg": ("en", "dark"),
    "architecture.ko.svg": ("ko", "light"),
    "architecture-dark.ko.svg": ("ko", "dark"),
}


def rendered():
    return {
        name: standalone("readme_architecture", lang, theme) + "\n"
        for name, (lang, theme) in ASSETS.items()
    }


def write(directory=README_ASSETS):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in rendered().items():
        (directory / name).write_text(text, encoding="utf-8")


def stale(directory=README_ASSETS):
    directory = Path(directory)
    return [
        name for name, text in rendered().items()
        if not (directory / name).is_file() or (directory / name).read_text(encoding="utf-8") != text
    ]


def main(argv):
    if argv[:1] == ["--check"]:
        names = stale(*argv[1:2])
        if names:
            sys.exit("README diagrams differ from guide/generator/dg; run python3 -m dg.assets: " + ", ".join(names))
        print("README diagrams match guide/generator/dg.")
        return
    write(*argv[:1])


if __name__ == "__main__":
    main(sys.argv[1:])
