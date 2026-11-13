"""Page through actual CSV records without rendering the entire dataset as options."""

import csv
import re
from pathlib import Path

from flask import current_app


PAGE_SIZE = 100


def available_samples():
    path = Path(current_app.config["SENSITIVITY_CSV"]).resolve()
    stat = path.stat()
    stamp = (str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    with current_app.extensions["sensitivity_lock"]:
        cached = current_app.extensions.get("sensitivity_sample_count")
        if cached is None or cached[0] != stamp:
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream)
                next(reader, None)
                # Match read_sample's logical row indices, including quoted newlines.
                count = sum(1 for _ in reader)
            cached = (stamp, count)
            current_app.extensions["sensitivity_sample_count"] = cached
    all_rows = range(cached[1])
    configured = current_app.config["SENSITIVITY_SAMPLES"]
    if configured is None:
        return all_rows
    return tuple(sorted(set(index for index in configured if index in all_rows)))


def lookup_rules(samples):
    """One source for lookup hints, browser constraints, and server errors."""
    first, last = (samples[0], samples[-1]) if samples else (None, None)
    contiguous = bool(samples) and last - first + 1 == len(samples)
    return {
        "first": first, "last": last, "contiguous": contiguous,
        "placeholder": f"{first}–{last}" if contiguous else "등록된 번호",
        "allowed_ids": None if contiguous else list(samples),
        "integer_error": "샘플 번호를 정수로 입력하세요.",
        "range_error": (f"샘플 번호는 {first}–{last} 범위의 정수로 입력하세요." if contiguous
                        else "등록되지 않은 샘플 번호입니다. 선택 목록의 번호를 확인하세요."),
    }


def sample_index(value, samples):
    # Reject fractions/exponents instead of truncating or normalizing an ID.
    rules = lookup_rules(samples)
    if not isinstance(value, (str, int)) or isinstance(value, bool) or not re.fullmatch(r"-?[0-9]+", str(value)):
        raise ValueError(rules["integer_error"])
    index = int(value)
    if index not in samples:
        raise ValueError(rules["range_error"])
    return index


def sample_page(samples, *, sample=None, page=None):
    total = len(samples)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    if sample is not None:
        selected = sample_index(sample, samples)
        number = samples.index(selected) // PAGE_SIZE + 1
    else:
        try:
            number = int(page) if page is not None else 1
        except (TypeError, ValueError):
            raise ValueError("페이지 번호를 정수로 입력하세요.") from None
        if not 1 <= number <= pages:
            raise ValueError("샘플 목록의 페이지 범위를 벗어났습니다.")
        selected = None
    visible = samples[(number - 1) * PAGE_SIZE:number * PAGE_SIZE]
    if selected is None and visible:
        selected = 3 if 3 in visible else visible[0]
    return {"samples": visible, "total": total, "page": number, "pages": pages,
            "selected": selected, "first": samples[0] if total else None,
            "last": samples[-1] if total else None, "lookup": lookup_rules(samples)}
