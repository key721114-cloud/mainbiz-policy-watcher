"""중소벤처기업부_사업공고 API 어댑터.

공공데이터포털: https://www.data.go.kr/data/15113297/openapi.do
Base URL: apis.data.go.kr/1421000/mssBizService_v2 (XML 응답)
2026-09-21 실제 호출로 검증 완료 (resultCode 00, totalCount 2200대).
"""
from __future__ import annotations

import time

import requests

from common.relay import get as relay_get
from xml.etree import ElementTree as ET

from adapters.base import Adapter
from common.schema import Announcement
from common.text import strip_html

BASE_URL = "https://apis.data.go.kr/1421000/mssBizService_v2/getbizList_v2"
# 2026-11~12월 API 트랙 실패의 대부분이 이 API의 페이지 1개 Read timeout이었음 -
# 20여 페이지 중 하나만 느려도 소스 전체가 실패하므로 페이지 단위로 재시도한다.
# (개발계정 하루 100건 한도가 있어 재시도는 페이지당 최대 2회로 제한)
RETRY_ATTEMPTS = 3
RETRY_WAIT_SECONDS = 10


class MSSAdapter(Adapter):
    source = "MSS"
    source_name = "중소벤처기업부"

    def __init__(self, service_key: str, num_of_rows: int = 100, max_pages: int = 30, timeout: int = 60):
        self.service_key = service_key
        self.num_of_rows = num_of_rows
        self.max_pages = max_pages
        self.timeout = timeout

    def fetch(self) -> list[Announcement]:
        results: list[Announcement] = []
        total_count = None
        page = 1
        while page <= self.max_pages:
            resp = self._get_page(page)
            root = ET.fromstring(resp.content)

            result_code = root.findtext(".//resultCode")
            if result_code != "00":
                result_msg = root.findtext(".//resultMsg")
                raise RuntimeError(f"[MSS] API 오류 resultCode={result_code} resultMsg={result_msg}")

            if total_count is None:
                total_count = int(root.findtext(".//totalCount") or "0")

            items = root.findall(".//item")
            if not items:
                break

            for item in items:
                item_id = (item.findtext("itemId") or "").strip()
                title = (item.findtext("title") or "").strip()
                start = (item.findtext("applicationStartDate") or "").strip() or None
                end = (item.findtext("applicationEndDate") or "").strip() or None
                view_url = (item.findtext("viewUrl") or "").strip()
                writer_position = (item.findtext("writerPosition") or "").strip()
                content = strip_html(item.findtext("dataContents"))

                period_text = "~".join(p for p in (start, end) if p)
                results.append(
                    Announcement(
                        source=self.source,
                        source_name=self.source_name,
                        title=title,
                        org=writer_position or self.source_name,
                        period_text=period_text,
                        period_start=start,
                        period_end=end,
                        url=view_url,
                        collect_method="API",
                        stage="모집공고",
                        external_id=f"MSS-{item_id}",
                        content=content,
                    )
                )

            if self.num_of_rows * page >= total_count:
                break
            page += 1

        return results

    def _get_page(self, page: int) -> requests.Response:
        for attempt in range(1, RETRY_ATTEMPTS + 1):
            try:
                resp = relay_get(
                    BASE_URL,
                    params={
                        "serviceKey": self.service_key,
                        "pageNo": page,
                        "numOfRows": self.num_of_rows,
                        "type": "xml",
                    },
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                return resp
            except (requests.Timeout, requests.ConnectionError) as exc:
                if attempt == RETRY_ATTEMPTS:
                    raise
                print(f"[MSS] {page}페이지 {attempt}차 시도 실패({exc.__class__.__name__}) - {RETRY_WAIT_SECONDS}초 후 재시도")
                time.sleep(RETRY_WAIT_SECONDS)
        raise AssertionError("unreachable")
