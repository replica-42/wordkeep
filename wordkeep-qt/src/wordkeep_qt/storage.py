"""Replace local UTF-8 files without exposing partial writes."""

from pathlib import Path
from tempfile import NamedTemporaryFile


def atomic_write(path: Path, text: str) -> None:
    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
    )
    pending = Path(stream.name)
    try:
        with stream:
            stream.write(text)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
