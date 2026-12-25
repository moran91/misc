"""The machine's memory: a journal that survives a power cut at any moment.

One JSON line per change, written and flushed to the disk BEFORE the machine acts on it. Every line carries a
running number and a checksum. After a power cut the last line may be torn: it is dropped, because whatever it
announced had not begun. Damage anywhere else is remembered under the key "damaged" until the recovery has dealt with
it: what was written after the damage is certain, everything else is not (every line holds complete values).
"""

import json
import os
import zlib
from pathlib import Path


class StorageError(Exception):
    pass


def _line(n: int, data: dict) -> str:
    body = json.dumps(data, separators=(",", ":"), sort_keys=True)
    return f"{n}\t{zlib.crc32(f'{n}{body}'.encode()):08x}\t{body}\n"


def _parse(raw: bytes) -> tuple[int, dict]:
    n, crc, body = raw.decode().split("\t", 2)
    if f"{zlib.crc32(f'{n}{body}'.encode()):08x}" != crc:
        raise ValueError("checksum")
    return int(n), json.loads(body)


class Store:
    COMPACT_AT = 4000

    def __init__(self, directory, sync: bool = True):
        self.dir = Path(directory)
        self.path = self.dir / "journal.jsonl"
        self.sync = sync
        self.data: dict = {}
        self.torn = False               # only the last line was lost: normal after a power cut
        self.fresh = False              # there was no journal at all
        self.n = 0
        self.lines = 0
        self.dead = False               # tests: the process has been "killed", nothing gets written any more
        self.on_write = None
        self._file = None
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            self._load()
            self._compact()
        except OSError as e:
            raise StorageError(f"cannot use {self.dir}: {e}") from e

    def _load(self) -> None:
        if not self.path.exists():
            self.fresh = True
            return
        raw = self.path.read_bytes()
        lines = raw.split(b"\n")
        complete, rest = lines[:-1], lines[-1]
        self.torn = bool(rest)
        last = len(complete) - 1
        sure = None                                 # keys written after the last damage
        for i, line in enumerate(complete):
            try:
                n, change = _parse(line)
            except (ValueError, UnicodeDecodeError):
                if i == last:
                    self.torn = True
                else:
                    sure = set()
                continue
            if i and n != self.n + 1 and sure != set():
                sure = set()                        # lines are missing
            self.n = n
            self._apply(change)
            if sure is not None:
                sure.update(change)
        if sure is not None:
            self.data["damaged"] = sorted(sure)
        self.lines = len(complete)
        if not complete:
            self.fresh = True

    def _apply(self, change: dict) -> None:
        for k, v in change.items():
            if v is None:
                self.data.pop(k, None)
            else:
                self.data[k] = v

    def _compact(self) -> None:
        """Rewrite the journal as a single line. The old file stays valid until the new one is complete."""
        tmp = self.path.with_suffix(".new")
        self.n += 1
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(_line(self.n, self.data))
            f.flush()
            if self.sync:
                os.fsync(f.fileno())
        os.replace(tmp, self.path)
        if self.sync:
            fd = os.open(self.dir, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        if self._file:
            self._file.close()
        self._file = open(self.path, "a", encoding="utf-8")
        self.lines = 1

    # --- use ------------------------------------------------------------------------------------------

    @property
    def damaged(self) -> bool:
        return "damaged" in self.data

    def certain(self, key: str) -> bool:
        return not self.damaged or key in self.data["damaged"]

    def __getitem__(self, key):
        return self.data.get(key)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def put(self, key: str, value) -> None:
        self.update({key: value})

    def update(self, change: dict) -> None:
        """Several keys in one line: either all of them are remembered or none."""
        change = {k: v for k, v in change.items() if self.data.get(k) != v}
        if not change:
            return
        if self.on_write:
            self.on_write(change)
        if self.dead:
            return
        change = json.loads(json.dumps(change))             # what is in memory is exactly what is on the disk
        try:
            self._file.write(_line(self.n + 1, change))
            self._file.flush()
            if self.sync:
                os.fsync(self._file.fileno())
            self.n += 1
            self.lines += 1
            self._apply(change)
            if self.lines > self.COMPACT_AT:
                self._compact()
        except OSError as e:
            raise StorageError(str(e)) from e

    def group(self, prefix: str) -> dict:
        """All keys 'prefix:name' as {name: value}."""
        p = prefix + ":"
        return {k[len(p):]: v for k, v in self.data.items() if k.startswith(p)}

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None


class Records:
    """Food-safety records, one JSON line per dish. Only ever appended to; one file per month."""

    def __init__(self, directory, sync: bool = True):
        self.dir = Path(directory)
        self.sync = sync
        self.dead = False
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise StorageError(str(e)) from e

    def append(self, month: str, record: dict) -> None:
        if self.dead:
            return
        path = self.dir / f"dishes-{month}.jsonl"
        try:
            torn = path.exists() and path.stat().st_size > 0
            if torn:
                with open(path, "rb") as f:
                    f.seek(-1, os.SEEK_END)
                    torn = f.read(1) != b"\n"
            with open(path, "a", encoding="utf-8") as f:
                f.write(("\n" if torn else "") + json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                f.flush()
                if self.sync:
                    os.fsync(f.fileno())
        except OSError as e:
            raise StorageError(str(e)) from e

    def read_all(self) -> list[dict]:
        out = []
        for path in sorted(self.dir.glob("dishes-*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass                                # a line torn by a power cut; the dish is written again
        return out
