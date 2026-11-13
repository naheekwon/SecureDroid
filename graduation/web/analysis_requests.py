"""Bound duplicate submissions for the single-process, threaded local server.

New form = new calculation. Replaying the same form returns its saved result.
The completed-request cache is ephemeral; result documents remain on disk.
"""

from collections import OrderedDict
from threading import Lock
from time import monotonic
import secrets

from flask import abort, current_app, session
from itsdangerous import BadSignature, URLSafeTimedSerializer


class AnalysisBusy(Exception):
    pass


class AnalysisCoordinator:
    def __init__(self, *, ttl=600, limit=128):
        self._lock = Lock()
        self._completed = OrderedDict()
        self._ttl, self._limit = ttl, limit

    def execute(self, key, calculate_and_save):
        if not self._lock.acquire(blocking=False):
            raise AnalysisBusy()
        try:
            now = monotonic()
            for old_key, (_, expires) in list(self._completed.items()):
                if expires <= now:
                    del self._completed[old_key]
            if key is not None and key in self._completed:
                return self._completed[key][0], True
            # Exceptions never enter the cache and always release the execution lock.
            result_id = calculate_and_save()
            if key is not None:
                self._completed[key] = (result_id, monotonic() + self._ttl)
                while len(self._completed) > self._limit:
                    self._completed.popitem(last=False)
            return result_id, False
        finally:
            self._lock.release()


def _signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="securedroid-analysis-submission-v1")


def new_submission():
    return _signer().dumps({"csrf": session["sensitivity_csrf"], "nonce": secrets.token_urlsafe(24)})


def submission_id(token):
    # Old local forms/clients remain usable. All requests still require CSRF and
    # share the execution lock; the current UI always supplies a signed nonce.
    if not token:
        return None
    try:
        value = _signer().loads(token, max_age=3600)
        if not secrets.compare_digest(value["csrf"], session["sensitivity_csrf"]):
            raise ValueError("Different browser session")
        return value["nonce"]
    except (BadSignature, KeyError, TypeError, ValueError):
        abort(400, description="분석 요청이 만료되었거나 유효하지 않습니다. 샘플 선택 화면에서 다시 실행하세요.")
