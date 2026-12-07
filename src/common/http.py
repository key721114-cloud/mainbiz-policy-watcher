"""크롤러/어댑터가 공유하는 requests 세션.

일부 국내 공공기관 사이트(예: 소진공)는 구식 SSL 설정을 쓰고 있어
파이썬 최신 OpenSSL 기본값으로는 handshake가 실패한다
(SSLV3_ALERT_HANDSHAKE_FAILURE). 이를 완화한 세션을 공용으로 둔다.
"""
from __future__ import annotations

import ssl

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class _LegacySSLAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.set_ciphers("DEFAULT@SECLEVEL=1")
        try:
            ctx.options |= ssl.OP_LEGACY_SERVER_CONNECT  # Python 3.12+/OpenSSL 3.x
        except AttributeError:
            pass
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


_session: requests.Session | None = None


def get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        # 접속 단계 실패(ConnectTimeout 등)는 요청이 서버에 닿기 전이라 POST여도 재시도해도 안전하다.
        # (KOSMES가 2026-12월 ConnectTimeout으로 며칠 연속 실패한 적 있음)
        retry = Retry(total=None, connect=2, read=0, status=0, other=0, backoff_factor=5)
        _session.mount("https://", _LegacySSLAdapter(max_retries=retry))
    return _session
