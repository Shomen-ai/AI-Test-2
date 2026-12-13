"""Распознавание одной страницы в отдельном процессе с ограничением времени со стороны родителя."""
import os
import sys
from pathlib import Path


def main():
    source = Path(sys.argv[1]).resolve()
    runtime = Path(sys.argv[2]).resolve()
    # Relative paths also support Cyrillic parent directories on Windows.
    os.chdir(runtime)
    os.environ["OMP_THREAD_LIMIT"] = "2"
    os.environ.pop("TESSDATA_PREFIX", None)
    from tesserocr import PyTessBaseAPI
    from PIL import Image

    with PyTessBaseAPI(path=".", lang="rus+eng") as api, Image.open(source) as image:
        if not {"rus", "eng"}.issubset(api.GetLoadedLanguages()):
            raise RuntimeError("Both rus and eng must load")
        api.SetImage(image)
        sys.stdout.buffer.write(api.GetTSVText(0).encode("utf-8"))


if __name__ == "__main__":
    main()
