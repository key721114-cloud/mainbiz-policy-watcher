"""조달청_나라장터 입찰공고정보서비스 어댑터.

공공데이터포털: https://www.data.go.kr/data/15129394/openapi.do
Base URL: apis.data.go.kr/1230000/ad/BidPublicInfoService (JSON/XML)
2026-09-21 실제 호출로 검증 완료 (resultCode 00).

PRD 상 나라장터는 '모집공고'가 아니라 이미 선정된 사업자가 지원금을
집행(장비·용역 구매)하는 '조달 계약' 단계 정보다. 따라서:
  - stage="집행단계" 로 명확히 표시해 다른 소스(모집공고)와 구분한다.
  - 신규 공고 조기포착용이 아니라 선정 사업 후속 추적용 보조 소스이므로,
    API 자체가 bidNtceNm(공고명) 키워드 검색을 지원하는 점을 활용해
    keywords.env 키워드로 직접 필터링해서 불필요한 대량 수집을 피한다.
  - 한 번의 날짜범위 조회 허용 폭이 2026-11경 약 1개월 → 7일로 줄었다(resultCode 07
    "입력범위값 초과 에러"). 그걸 결과 없음으로 오인해 11월 중순부터 계속 0건이었음.
    그래서 lookback_days(21일)를 MAX_WINDOW_DAYS 구간으로 쪼개 조회하고,
    정상/데이터없음 외의 resultCode는 예외로 올려 소스 실패로 드러나게 한다.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import requests

from common.relay import get as relay_get

from adapters.base import Adapter
from common.schema import Announcement
from dedup import normalize_title

BASE_URL = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService"

# 업무구분별 오퍼레이션. 지원사업 집행에서 흔한 물품·용역만 우선 대상으로 한다.
OPERATIONS = {
    "THNG": "getBidPblancListInfoThngPPSSrch",  # 물품
    "SERVC": "getBidPblancListInfoServcPPSSrch",  # 용역
}

# 한 번 조회할 수 있는 최대 일수(시작일 00:00 ~ 종료일 23:59, 양 끝 포함)
MAX_WINDOW_DAYS = 7
OK_CODES = {"00"}
NO_DATA_CODES = {"03"}  # 데이터 없음 - 이 둘 외의 resultCode는 오류로 본다
RETRY_ATTEMPTS = 3
RETRY_WAIT_SECONDS = 10

DETAIL_URL_TMPL ="https://www.g2b.go.kr/ep/invitation/publicity/bidPublicityDtl.do?bidno={no}&bidseq={ord}"


class G2BAdapter(Adapter):
    source = "G2B"
    source_name = "나라장터(조달청)"

    def __init__(
        self,
        service_key: str,
        keywords: list[str],
        exclude_keywords: list[str] | None = None,
        lookback_days: int = 21,
        num_of_rows: int = 100,
        max_pages_per_call: int = 10,
        timeout: int = 60,
    ):
        self.service_key = service_key
        self.keywords = keywords
        self.exclude_keywords = exclude_keywords or []
        self.lookback_days = lookback_days
        self.num_of_rows = num_of_rows
        self.max_pages_per_call = max_pages_per_call
        self.timeout = timeout

    def fetch(self) -> list[Announcement]:
        if not self.keywords:
            return []

        windows = self._date_windows(datetime.now())

        seen_ids: set[str] = set()
        by_title_org: dict[tuple[str, str], Announcement] = {}
        excluded = 0

        for op_key, operation in OPERATIONS.items():
            for keyword in self.keywords:
                rows = []
                for begin, end in windows:
                    rows.extend(self._fetch_operation(operation, keyword, begin, end))
                for row in rows:
                    bid_no = row.get("bidNtceNo") or ""
                    bid_ord = row.get("bidNtceOrd") or "000"
                    uid = f"{bid_no}-{bid_ord}"
                    if not bid_no or uid in seen_ids:
                        continue
                    seen_ids.add(uid)

                    title = (row.get("bidNtceNm") or "").strip()
                    if any(ex in title for ex in self.exclude_keywords):
                        excluded += 1
                        continue
                    org = (row.get("ntceInsttNm") or row.get("dminsttNm") or "").strip()
                    start = (row.get("bidBeginDt") or "").strip() or None
                    end_dt = (row.get("bidClseDt") or "").strip() or None
                    url = (row.get("bidNtceDtlUrl") or row.get("bidNtceUrl") or "").strip()
                    if not url:
                        url = DETAIL_URL_TMPL.format(no=bid_no, ord=bid_ord)

                    period_text = "~".join(p for p in (start, end_dt) if p)
                    item = (
                        Announcement(
                            source=self.source,
                            source_name=self.source_name,
                            title=title,
                            org=org or self.source_name,
                            period_text=period_text,
                            period_start=start,
                            period_end=end_dt,
                            url=url,
                            collect_method="API",
                            stage="집행단계",
                            external_id=f"G2B-{uid}",
                        )
                    )
                    # 정정공고·재공고로 같은 제목/기관이 여러 번 올라오므로 하나만 남긴다.
                    # 대표는 external_id가 가장 작은 것으로 고정(실행마다 바뀌면 메일 중복 발송 위험).
                    dedup_key = (normalize_title(title), org)
                    prior = by_title_org.get(dedup_key)
                    if prior is None or item.external_id < prior.external_id:
                        by_title_org[dedup_key] = item

        print(f"[G2B] 제외어로 {excluded}건 제외, 제목+기관 중복 병합 후 {len(by_title_org)}건")
        return list(by_title_org.values())

    def _date_windows(self, now: datetime) -> list[tuple[str, str]]:
        """오늘부터 lookback_days 전까지를 MAX_WINDOW_DAYS일 단위 (시작, 종료) 구간으로 쪼갠다."""
        windows = []
        end_day = now.date()
        first_day = end_day - timedelta(days=self.lookback_days)
        while end_day >= first_day:
            start_day = max(first_day, end_day - timedelta(days=MAX_WINDOW_DAYS - 1))
            windows.append((start_day.strftime("%Y%m%d0000"), end_day.strftime("%Y%m%d2359")))
            end_day = start_day - timedelta(days=1)
        return windows

    def _get_json(self, operation: str, params: dict) -> dict:
        # 7일 구간 분할로 한 번 수집에 70회 넘게 호출하게 되면서, 호출 1건의 Read timeout이
        # 소스 전체 실패로 번짐(2026-12-08 실제 발생) - MSS와 같은 방식으로 재시도한다.
        for attempt in range(1, RETRY_ATTEMPTS + 1):
            try:
                resp = relay_get(f"{BASE_URL}/{operation}", params=params, timeout=self.timeout)
                resp.raise_for_status()
                return resp.json()
            except (requests.Timeout, requests.ConnectionError) as exc:
                if attempt == RETRY_ATTEMPTS:
                    raise
                print(f"[G2B] {attempt}차 시도 실패({exc.__class__.__name__}) - {RETRY_WAIT_SECONDS}초 후 재시도")
                time.sleep(RETRY_WAIT_SECONDS)
        raise AssertionError("unreachable")

    def _fetch_operation(self, operation: str, keyword: str, begin: str, end: str) -> list[dict]:
        rows: list[dict] = []
        page = 1
        while page <= self.max_pages_per_call:
            payload = self._get_json(
                operation,
                {
                    "serviceKey": self.service_key,
                    "pageNo": page,
                    "numOfRows": self.num_of_rows,
                    "inqryDiv": 1,
                    "inqryBgnDt": begin,
                    "inqryEndDt": end,
                    "bidNtceNm": keyword,
                    "type": "json",
                },
            )
            # 오류일 때는 최상위 키가 "response"가 아니라
            # "nkoneps.com.response.ResponseError"처럼 다른 이름으로 온다
            response = payload.get("response") or next(iter(payload.values()), {})
            header = response.get("header", {})
            code = header.get("resultCode")
            if code in NO_DATA_CODES:
                break
            if code not in OK_CODES:
                raise RuntimeError(f"G2B API 오류 {code}: {header.get('resultMsg')}")

            body = response.get("body", {})
            items = body.get("items") or []
            if isinstance(items, dict):
                items = [items]
            if not items:
                break

            rows.extend(items)
            if len(items) < self.num_of_rows:
                break
            page += 1

        return rows
