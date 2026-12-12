from pathlib import Path
from typing import BinaryIO, Protocol

from app.core.config import get_settings
from app.core.errors import FileTooLargeError

CHUNK_SIZE = 1024 * 1024


class Storage(Protocol):
    def save(self, key: str, source: BinaryIO, max_bytes: int) -> int: ...

    def open(self, key: str) -> BinaryIO: ...

    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir).resolve()

    def _path(self, key: str) -> Path:
        path = (self.base_dir / key).resolve()
        if not path.is_relative_to(self.base_dir):
            raise ValueError(f"Invalid storage key:{key}")
        return path

    def save(self, key: str, source: BinaryIO, max_bytes: int) -> int:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        with path.open("wb") as out:
            while chunck := source.read(CHUNK_SIZE):
                size += len(chunck)
                if size > max_bytes:
                    break
                out.write(chunck)
        if size > max_bytes:
            path.unlink(missing_ok=True)
            raise FileTooLargeError(f"File is larger than {max_bytes // (1024 * 1024)} MB")
        return size

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def get_storage() -> Storage:
    return LocalStorage(get_settings().storage_dir)
