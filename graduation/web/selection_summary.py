"""Small, revision-aware display caches; never cache calculation or form tokens."""

from collections import OrderedDict
from pathlib import Path
from threading import RLock
from graduation.web.analysis_history import history_paths


def file_revision(path):
    if path is None:
        return None
    path = Path(path).resolve()
    try:
        stat = path.stat()
    except FileNotFoundError:
        return (str(path), None)
    # ctime/inode also catch replacements and same-size edits with restored mtime.
    return (str(path), stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


class SelectionSummaryCache:
    def __init__(self):
        self.lock = RLock()
        self.rows = OrderedDict()
        self.coverage = None

    def recent(self, root, revision, load):
        paths = history_paths(root)
        recent = []
        visited = set()
        with self.lock:
            for path in paths:
                visited.add(str(path.absolute()))
                stamp = file_revision(path)
                key = str(path.absolute())
                version = (revision, stamp)
                cached = self.rows.get(key)
                if cached is None or cached[0] != version:
                    row = load(path)
                    # Do not retain a summary if the file changed during validation.
                    if file_revision(path) == stamp:
                        self.rows[key] = (version, row)
                    else:
                        self.rows.pop(key, None)
                else:
                    row = cached[1]
                if key in self.rows:
                    self.rows.move_to_end(key)
                if row is not None:
                    recent.append(dict(row))
                if len(recent) == 20:
                    break
            visible = visited
            for key in tuple(self.rows):
                if key not in visible:
                    del self.rows[key]
            # Rejected/old-version records must not make the summary cache grow
            # with the complete archive. The displayed list still has 20 items.
            while len(self.rows) > 128:
                self.rows.popitem(last=False)
        return recent

    def documented(self, revision, load):
        with self.lock:
            if self.coverage is None or self.coverage[0] != revision:
                self.coverage = (revision, load())
            return dict(self.coverage[1])
