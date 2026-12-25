"""The journal: whatever happens to the file, the program knows what it can rely on."""

import json
import random

import pytest

from pasta_cell.store import Records, StorageError, Store


def filled(path, n=30):
    s = Store(path, sync=False)
    states = [dict(s.data)]
    r = random.Random(1)
    for i in range(n):
        s.update({r.choice("abcdefgh"): r.choice([None, i, {"x": i, "text": "äöü"}, [1, 2, i]]), "i": i})
        states.append(json.loads(json.dumps(s.data)))
    s.close()
    return states


def test_everything_comes_back(tmp_path):
    states = filled(tmp_path)
    s = Store(tmp_path)
    assert s.data == states[-1] and not s.damaged and not s.torn


def test_power_cut_at_every_byte(tmp_path):
    """Cut the file anywhere: the memory is always exactly one of the states that really existed, and never 'damaged'."""
    states = filled(tmp_path / "a", 12)
    raw = (tmp_path / "a" / "journal.jsonl").read_bytes()
    ends = [i + 1 for i, b in enumerate(raw) if b == 10]
    for cut in range(ends[0], len(raw) + 1):
        d = tmp_path / "b"
        d.mkdir(exist_ok=True)
        (d / "journal.jsonl").write_bytes(raw[:cut])
        s = Store(d, sync=False)
        whole = sum(e <= cut for e in ends)
        assert s.data == states[whole - 1], cut
        assert not s.damaged
        s.close()


def test_damage_in_the_middle_is_noticed_and_remembered(tmp_path):
    s = Store(tmp_path, sync=False)
    for k, v in (("a", 1), ("b", 1), ("c", 1), ("b", 2), ("d", 1)):
        s.put(k, v)
    s.close()
    path = tmp_path / "journal.jsonl"
    lines = path.read_bytes().split(b"\n")
    lines[3] = lines[3][:-3] + b"#" + lines[3][-2:]                  # the line that set c
    path.write_bytes(b"\n".join(lines))
    s = Store(tmp_path, sync=False)
    assert s.damaged and s["c"] is None
    assert [k for k in "abcd" if s.certain(k)] == ["b", "d"]        # written after the damage
    s.close()
    s = Store(tmp_path, sync=False)                                  # another power cut before anybody looked
    assert s.damaged and not s.certain("a") and s.certain("b")
    s.put("damaged", None)                                           # the recovery has dealt with it
    assert not s.damaged and s.certain("a")
    s.close()
    assert not Store(tmp_path, sync=False).damaged


def test_missing_line_counts_as_damage(tmp_path):
    filled(tmp_path)
    path = tmp_path / "journal.jsonl"
    lines = path.read_bytes().split(b"\n")
    path.write_bytes(b"\n".join(lines[:9] + lines[10:]))
    assert Store(tmp_path, sync=False).damaged


@pytest.mark.parametrize("junk", [b"", b"\x00" * 500, b"hello\n", b"\xff\xfe\n\xff\n"])
def test_rubbish_instead_of_a_journal(tmp_path, junk):
    (tmp_path / "journal.jsonl").write_bytes(junk)
    s = Store(tmp_path, sync=False)
    s.put("x", 1)
    s.close()
    assert Store(tmp_path, sync=False)["x"] == 1


def test_compaction_keeps_the_state(tmp_path):
    s = Store(tmp_path, sync=False)
    s.COMPACT_AT = 50
    for i in range(500):
        s.put(f"k{i % 7}", i)
    assert s.lines <= 51
    want = dict(s.data)
    s.close()
    assert Store(tmp_path, sync=False).data == want


def test_power_cut_while_compacting(tmp_path):
    states = filled(tmp_path)
    (tmp_path / "journal.new").write_text("half a li")
    assert Store(tmp_path, sync=False).data == states[-1]


def test_full_disk_is_an_error_and_changes_nothing(tmp_path):
    class Full:
        def write(self, *_):
            raise OSError(28, "No space left on device")

        def flush(self):
            pass
    s = Store(tmp_path, sync=False)
    s.put("a", 1)
    s._file = Full()
    with pytest.raises(StorageError):
        s.put("a", 2)
    assert s["a"] == 1                              # the program must not believe what is not on the disk


def test_same_value_is_not_written_again(tmp_path):
    s = Store(tmp_path, sync=False)
    s.put("a", {"b": 1})
    n = s.lines
    s.put("a", {"b": 1})
    assert s.lines == n


def test_records_survive_a_torn_line(tmp_path):
    r = Records(tmp_path, sync=False)
    r.append("2026-01", {"n": 1})
    with open(tmp_path / "dishes-2026-01.jsonl", "a") as f:
        f.write('{"n": 2, "dis')
    r = Records(tmp_path, sync=False)
    r.append("2026-01", {"n": 3})
    r.append("2026-02", {"n": 4})
    assert [x["n"] for x in r.read_all()] == [1, 3, 4]
