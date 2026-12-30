"""Where documents, settings and models are kept.

The app was called OCRLLM until version 0.19. Whoever used it then keeps the folder and
the files of that time, so that nothing has to be moved.
"""

import os
from pathlib import Path

from platformdirs import user_data_dir

NAME, OLD_NAME = "Varak", "OCRLLM"


def data_folder() -> Path:
    if chosen := os.environ.get("VARAK_DATA"):
        return Path(chosen)
    new, old = (Path(user_data_dir(x, appauthor=False)) for x in (NAME, OLD_NAME))
    return old if (old / "ocrllm.db").exists() and not (new / "varak.db").exists() else new


def library(data: Path) -> Path:
    """The database with all documents."""
    old = data / "ocrllm.db"
    return old if old.exists() else data / "varak.db"
