"""공공 API GET 요청 공용 함수 - 직접 접속 실패 시 Vercel 서울 중계(api/relay.js)로 우회.

GitHub Actions(해외 리전)에서 apis.data.go.kr / www.bizinfo.go.kr 접속 단계가
ConnectTimeout으로 자주 실패한다(2026-12월 API 수집 실행의 약 2/3). 접속 단계 실패라면
요청이 서버에 닿기 전이므로, 그 호스트는 이후 같은 실행 동안 중계로만 보낸다
(G2B처럼 호출이 70회 넘는 소스에서 매번 직접 접속을 기다리지 않도록).
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

import requests

RELAY_URL = os.environ.get(
    "API_RELAY_URL", "https://policy-watcher-key721114-6031s-projects.vercel.app/api/relay"
)
DIRECT_CONNECT_TIMEOUT = 10
_relayed_hosts: set[str] = set()


def get(url: str, params: dict | None = None, timeout: int = 30) -> requests.Response:
    host = urlparse(url).netloc
    if host not in _relayed_hosts:
        try:
            return requests.get(url, params=params, timeout=(DIRECT_CONNECT_TIMEOUT, timeout))
        except requests.ConnectionError as exc:  # ConnectTimeout 포함 - 접속 단계 실패만
            if not RELAY_URL:
                raise
            print(f"[RELAY] {host} 직접 접속 실패({exc.__class__.__name__}) - 이후 중계로 전환")
            _relayed_hosts.add(host)

    full_url = requests.Request("GET", url, params=params).prepare().url
    resp = requests.post(RELAY_URL, json={"url": full_url}, timeout=timeout + 15)
    if resp.headers.get("X-Relay-Error"):
        # 중계가 대상 서버에 못 닿음 - 어댑터의 재시도 루프가 잡도록 접속 오류로 올린다
        raise requests.ConnectionError(f"중계 실패: {resp.text[:200]}")
    return resp
