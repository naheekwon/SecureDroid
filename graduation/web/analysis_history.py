"""Optional display history. Archived result files remain independently readable.

No web administration route: resetting this list is an explicit local operation.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile

NAME = "display-history.json"


def _ids(document):
    if not isinstance(document, dict) or document.get("version") != 1:
        raise ValueError("Unsupported display history")
    ids = document.get("result_ids")
    if not isinstance(ids, list) or any(not isinstance(i, str) or not re.fullmatch(r"[0-9a-f]{64}", i) for i in ids):
        raise ValueError("Invalid display history IDs")
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate display history IDs")
    return ids


def history_paths(root):
    root = Path(root)
    path = root / NAME
    if not path.exists():
        return sorted((root / "results").glob("*.json"),
                      key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
    ids = _ids(json.loads(path.read_text(encoding="utf-8")))
    return [root / "results" / (i + ".json") for i in ids
            if (root / "results" / (i + ".json")).is_file()]


@contextmanager
def _locked(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".display-history.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _write(root, ids):
    document = {"version": 1, "result_ids": ids}
    _ids(document)
    pending = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root,
                                         prefix=".history-", delete=False) as stream:
            pending = Path(stream.name)
            json.dump(document, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, root / NAME)
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def record_result(root, record_id):
    """Append only after a real result is committed; legacy stores keep their mode."""
    root = Path(root)
    with _locked(root):
        if not (root / NAME).exists():
            return
        ids = _ids(json.loads((root / NAME).read_text(encoding="utf-8")))
        if not (root / "results" / (record_id + ".json")).is_file():
            raise ValueError("Cannot display a missing result")
        # A replay must not move a previously recorded result to the top.
        if record_id not in ids:
            _write(root, [record_id, *ids])


def reset_history(root, backup):
    root, backup = Path(root), Path(backup)
    with _locked(root):
        previous = {"version": 1, "result_ids": [p.stem for p in history_paths(root)],
                    "previous_manifest": json.loads((root / NAME).read_text()) if (root / NAME).exists() else None,
                    "backed_up_at": datetime.now(timezone.utc).isoformat()}
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open("x", encoding="utf-8") as stream:
            json.dump(previous, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        _write(root, [])


def restore_history(root, backup):
    root = Path(root)
    ids = _ids(json.loads(Path(backup).read_text()))
    with _locked(root):
        if any(not (root / "results" / (i + ".json")).is_file() for i in ids):
            raise ValueError("Archived results required by backup are missing")
        _write(root, ids)


if __name__ == "__main__":
    from graduation.core.paths import OUTPUTS_DIR
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--reset", type=Path, metavar="BACKUP")
    action.add_argument("--restore", type=Path, metavar="BACKUP")
    args = parser.parse_args()
    if not args.store.resolve().is_relative_to(OUTPUTS_DIR.resolve()):
        parser.error("Store must belong to this workspace's graduation/outputs")
    if args.reset:
        reset_history(args.store, args.reset)
    else:
        restore_history(args.store, args.restore)
