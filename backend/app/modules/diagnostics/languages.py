"""Загрузка языков в отдельном процессе с теми же параметрами, что у OCR."""
import os
import sys


if __name__ == "__main__":
    os.chdir(sys.argv[1])
    os.environ["OMP_THREAD_LIMIT"] = "2"
    os.environ.pop("TESSDATA_PREFIX", None)
    from tesserocr import PyTessBaseAPI

    with PyTessBaseAPI(path=".", lang="rus+eng") as api:
        if not {"rus", "eng"}.issubset(api.GetLoadedLanguages()):
            sys.exit(1)
