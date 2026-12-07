from __future__ import annotations

import re

_YYYYMMDD = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
# 날짜 뒤에 "09:00" 같은 시각이 붙어도(KEIT 등) 날짜만 뽑아낸다.
_PERIOD_DASHED = re.compile(r"(\d{4}-\d{2}-\d{2})(?:\s+\d{2}:\d{2})?\s*~\s*(\d{4}-\d{2}-\d{2})(?:\s+\d{2}:\d{2})?")
# KOSMES의 '유효일(마감기한)'처럼 범위가 아니라 날짜 하나만 오는 경우 - 마감일로 취급한다.
_SINGLE_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})$")


def yyyymmdd_to_dashed(raw: str | None) -> str | None:
    """"20260921" -> "2026-09-21". 이미 형식이 다르면 원본을 그대로 반환."""
    if not raw:
        return None
    m = _YYYYMMDD.match(raw.strip())
    if not m:
        return raw.strip() or None
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


_ANY_DATE = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")


def extract_date(text: str | None) -> str | None:
    """"2019-03-28", "2026.10.23 13:00" 같은 텍스트에서 첫 날짜를 YYYY-MM-DD로 뽑는다."""
    m = _ANY_DATE.search(text or "")
    if not m:
        return None
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def extract_period(period_text: str | None) -> tuple[str | None, str | None]:
    """"2026-09-16 ~ 2026-12-31" 같은 자유 텍스트에서 시작/종료일을 뽑는다.
    매칭 실패 시 (None, None)."""
    if not period_text:
        return None, None
    m = _PERIOD_DASHED.search(period_text)
    if m:
        return m.group(1), m.group(2)
    m = _SINGLE_DATE.match(period_text.strip())
    if m:
        return None, m.group(1)
    return None, None
