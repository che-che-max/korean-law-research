"""Core logic for the Korean Law Research Actor.

This module has no Apify dependency on purpose: the MCP (JSON-RPC) client,
normalisation, citation parsing, mock data and the run summary live here so
they can be unit-tested with the Python standard library only.

Data source (verified 2026-12-25):
  * Official Ministry of Government Legislation (법제처) OPEN LAW MCP
    endpoint: https://www.law.go.kr/lawmcp (released 2026-11-30, v1.1.0
    2026-12-17, 38 tools). No login and no API key are required.
  * Protocol: HTTP POST, JSON-RPC 2.0, method "tools/call" (stateless; no
    initialize handshake needed). The tool response is a JSON *string* in
    result.content[0].text with Korean keys.
  * Terms: the National Law Information Center states that its law data is
    open to everyone and may be freely used including for commercial purposes
    (public data policy; public work license "Attribution required / 공공누리
    제1유형"). The source (법제처 국가법령정보센터) must be attributed and a
    source link is kept on every row. The data is not legal advice and has no
    binding legal effect. Excessive calls may be treated as abnormal access,
    so requests are spaced out (requestDelayMs) and 429/5xx are retried with
    backoff.
  * This Actor is an independent tool and is not affiliated with 법제처.

Sources that were measured and deliberately NOT used (2026-12-25):
  * KONEPS / 나라장터 (apis.data.go.kr): HTTP 401 SERVICE_KEY_IS_NULL without a
    service key; a data.go.kr account (Korean real-name sign-up) is required.
  * OpenDART (opendart.fss.or.kr): {"status":"010"} without an API key.
  * Bank of Korea ECOS, KOSIS: API key required.
  * korea.kr (정책브리핑) RSS: discontinued on 2026-07-01 (HTTP 404).
  * law.go.kr DRF Open API (www.law.go.kr/DRF/...): requires an OC key plus
    server IP / domain registration.
"""

from __future__ import annotations

import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

ACTOR_SLUG = "korean-law-research"
MCP_ENDPOINT = "https://www.law.go.kr/lawmcp"
USER_AGENT = "ApifyKoreanLawResearch/0.1 (+https://apify.com/upbeat_guidance)"
DATA_SOURCE_LIVE = "law.go.kr-mcp"
DATA_SOURCE_MOCK = "mock"

ROW_TYPES = ("law", "article", "situation-result", "precedent", "upcoming-change")

PRECEDENT_TEXT_LIMIT = 5000
SOURCE_DISCLAIMER = (
    "Data source: Ministry of Government Legislation (법제처) National Law Information Center "
    "OPEN LAW MCP (https://www.law.go.kr/lawmcp). Public data; attribution required. "
    "This is not legal advice and the data has no binding legal effect."
)

DEFAULT_MAX_RESULTS = 5
MAX_RESULTS_LIMIT = 50
DEFAULT_REQUEST_DELAY_MS = 500
REQUEST_DELAY_MAX_MS = 5000
DEFAULT_MAX_RETRIES = 3
MAX_RETRIES_LIMIT = 6
MAX_LAW_NAMES = 200
MAX_ARTICLE_CITATIONS = 500
MAX_SITUATION_QUERIES = 100
MAX_PRECEDENT_QUERIES = 100
MAX_ERROR_SAMPLES = 25

MOCK_DEFAULT_LAW_NAMES = ["근로기준법"]
MOCK_DEFAULT_ARTICLE_CITATIONS = ["근로기준법 제23조"]
MOCK_DEFAULT_SITUATION_QUERIES = ["회사가 갑자기 그만두라고 해요"]
MOCK_DEFAULT_PRECEDENT_QUERIES = ["부당해고"]

ROW_FIELDS = (
    "rowType",
    "query",
    "matchedBy",
    "lawName",
    "lawId",
    "lawType",
    "ministry",
    "ministryPhone",
    "departments",
    "effectiveDate",
    "promulgationDate",
    "promulgationNumber",
    "amendmentType",
    "mst",
    "upcomingChanges",
    "latestAmendmentReason",
    "article",
    "articleNo",
    "articleBranch",
    "articleTitle",
    "text",
    "paragraphs",
    "excerpt",
    "rank",
    "precId",
    "caseNo",
    "caseName",
    "decisionDate",
    "court",
    "caseType",
    "decisionType",
    "precedentSource",
    "bodyAvailable",
    "holdings",
    "summary",
    "referencedLaws",
    "referencedPrecedents",
    "textTruncated",
    "changeType",
    "changeCounts",
    "comparisonMethod",
    "changes",
    "sourceUrl",
    "dataSource",
    "mock",
    "fetchedAt",
)


class InputError(ValueError):
    """Raised when the Actor input is invalid."""


class McpError(RuntimeError):
    """Raised when the law.go.kr MCP endpoint cannot be read."""


class McpToolError(McpError):
    """Raised when the MCP server returns a JSON-RPC error for a tool call."""

    def __init__(self, message: str, code: Any = None):
        super().__init__(message)
        self.code = code


@dataclass
class Options:
    law_names: list[str] = field(default_factory=list)
    article_citations: list[str] = field(default_factory=list)
    situation_queries: list[str] = field(default_factory=list)
    precedent_queries: list[str] = field(default_factory=list)
    max_results_per_query: int = DEFAULT_MAX_RESULTS
    include_upcoming_changes: bool = False
    include_precedent_detail: bool = False
    precedent_search_in: str = "caseName"
    precedent_court: str | None = None
    precedent_date_from: str | None = None  # YYYYMMDD
    precedent_date_to: str | None = None  # YYYYMMDD
    mode: str = "live"
    request_delay_ms: int = DEFAULT_REQUEST_DELAY_MS
    max_retries: int = DEFAULT_MAX_RETRIES

    def has_queries(self) -> bool:
        return bool(
            self.law_names
            or self.article_citations
            or self.situation_queries
            or self.precedent_queries
        )


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def normalize_date(raw: Any) -> str | None:
    """Convert YYYYMMDD or YYYY-MM-DD to ISO date (YYYY-MM-DD); invalid -> None."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{8}", text):
        year, month, day = text[0:4], text[4:6], text[6:8]
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        year, month, day = text.split("-")
    else:
        return None
    try:
        datetime(int(year), int(month), int(day))
    except ValueError:
        return None
    return f"{year}-{month}-{day}"


def _clean_str(value: Any) -> str | None:
    """Return a stripped string, or None when missing / empty / '확인 불가'."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in ("확인 불가", "확인불가", "null"):
        return None
    return text


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().replace(",", "")
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return None


_FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
_ARTICLE_RE = re.compile(r"제?\s*(\d+)\s*조(?:\s*의\s*(\d+))?")
_ARTICLE_SUFFIX_OK = re.compile(
    r"^\s*(?:(?:제\s*\d+\s*[항호목]|[①-⑳]|\([^()]*\))\s*)*$"
)


def parse_citation(text: Any) -> dict[str, Any] | None:
    """Parse a Korean article citation like '근로기준법 제23조' or '민법 제76조의3'.

    Returns {"lawName": str, "articleNo": int, "branch": str} or None.
    Branch is "" when the article has no '의N' suffix.
    """
    if not isinstance(text, str):
        return None
    s = text.translate(_FULLWIDTH_DIGITS).strip()
    if not s:
        return None
    matches = list(_ARTICLE_RE.finditer(s))
    if not matches:
        return None
    match = matches[-1]
    law_name = s[: match.start()].strip()
    suffix = s[match.end():]
    if not law_name:
        return None
    # Reject a dangling '제' / '제-' left by malformed input such as '제-5조'.
    if law_name.endswith("제") or law_name.endswith("제-"):
        return None
    # Reject ambiguous strings that reference more than one article.
    if _ARTICLE_RE.search(law_name):
        return None
    if suffix and not _ARTICLE_SUFFIX_OK.match(suffix):
        return None
    article_no = int(match.group(1))
    if article_no <= 0:
        return None
    branch = match.group(2) or ""
    return {"lawName": law_name, "articleNo": article_no, "branch": branch}


def build_article_url(law_name: Any, article: Any) -> str | None:
    """Build the public National Law Information Center article URL."""
    law = _clean_str(law_name)
    art = _clean_str(article)
    if not law or not art:
        return None
    return "https://www.law.go.kr/법령/" + urllib.parse.quote(law) + "/" + urllib.parse.quote(art)


def build_precedent_url(prec_id: Any) -> str | None:
    pid = _clean_str(prec_id)
    if not pid:
        return None
    return "https://www.law.go.kr/LSW/precInfoP.do?precSeq=" + urllib.parse.quote(pid)


def _normalize_name(text: Any) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip().lower()


def pick_law_match(query: str, results: list[dict[str, Any]]) -> tuple[dict[str, Any], str] | None:
    """Pick the best search result for a law name query.

    Returns (item, matchedBy) where matchedBy is "exact", "alias" or "partial".
    """
    if not results:
        return None
    wanted = _normalize_name(query)
    for item in results:
        if _normalize_name(item.get("법령명")) == wanted:
            return item, "exact"
    for item in results:
        if _normalize_name(item.get("약칭")) == wanted:
            return item, "alias"
    return results[0], "partial"


def _blank_row(row_type: str, query: str, fetched_at: str, mock: bool) -> dict[str, Any]:
    row: dict[str, Any] = {name: None for name in ROW_FIELDS}
    row["rowType"] = row_type
    row["query"] = query
    row["dataSource"] = DATA_SOURCE_MOCK if mock else DATA_SOURCE_LIVE
    row["mock"] = bool(mock)
    row["fetchedAt"] = fetched_at
    return row


# ---------------------------------------------------------------------------
# MCP client
# ---------------------------------------------------------------------------


class LawMcpClient:
    """Minimal JSON-RPC client for https://www.law.go.kr/lawmcp (stdlib only)."""

    def __init__(
        self,
        endpoint: str = MCP_ENDPOINT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout: int = 60,
        delay_ms: int = 0,
        user_agent: str = USER_AGENT,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.endpoint = endpoint
        self.max_retries = max(0, int(max_retries))
        self.timeout = timeout
        self.delay_ms = max(0, int(delay_ms))
        self.user_agent = user_agent
        self.sleep = sleep
        self.api_calls = 0
        self.http_attempts = 0
        self._request_id = 0
        self._first_request_done = False

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _pace(self) -> None:
        if self._first_request_done and self.delay_ms:
            self.sleep(self.delay_ms / 1000.0)
        self._first_request_done = True

    def _post_once(self, body: bytes) -> bytes:
        req = urllib.request.Request(
            self.endpoint,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                "User-Agent": self.user_agent,
            },
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as response:
            return response.read()

    def _post_with_retry(self, body: bytes) -> bytes:
        attempt = 0
        while True:
            self._pace()
            self.http_attempts += 1
            try:
                return self._post_once(body)
            except urllib.error.HTTPError as error:
                retryable = error.code == 429 or 500 <= error.code < 600
                if not retryable or attempt >= self.max_retries:
                    detail = ""
                    try:
                        detail = error.read().decode("utf-8", "replace")[:400]
                    except Exception:  # pragma: no cover - defensive
                        detail = ""
                    raise McpError(f"HTTP {error.code} from law.go.kr MCP: {detail}") from error
                wait = self._retry_wait(error, attempt)
                attempt += 1
                self.sleep(wait)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
                if attempt >= self.max_retries:
                    raise McpError(f"Network error calling law.go.kr MCP: {error}") from error
                wait = min(30.0, (2 ** attempt) + random.uniform(0, 0.5))
                attempt += 1
                self.sleep(wait)

    @staticmethod
    def _retry_wait(error: urllib.error.HTTPError, attempt: int) -> float:
        retry_after = None
        try:
            retry_after = error.headers.get("Retry-After") if error.headers else None
        except Exception:  # pragma: no cover - defensive
            retry_after = None
        if retry_after:
            try:
                return min(60.0, max(0.0, float(retry_after)))
            except ValueError:
                pass
        return min(30.0, (2 ** attempt) + random.uniform(0, 0.5))

    def call_tool(self, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call one MCP tool and return the inner JSON object (Korean keys)."""
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments or {}},
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.api_calls += 1
        raw = self._post_with_retry(body).decode("utf-8", "replace")
        try:
            envelope = json.loads(raw)
        except json.JSONDecodeError as error:
            raise McpError(f"Non-JSON response from law.go.kr MCP: {raw[:200]}") from error
        if not isinstance(envelope, dict):
            raise McpError(f"Unexpected MCP response shape: {raw[:200]}")
        if envelope.get("error"):
            err = envelope["error"]
            message = err.get("message") if isinstance(err, dict) else str(err)
            code = err.get("code") if isinstance(err, dict) else None
            raise McpToolError(str(message or "unknown MCP tool error"), code=code)
        result = envelope.get("result") or {}
        content = result.get("content") or []
        texts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(str(block.get("text") or ""))
        text = "\n".join(texts).strip()
        if not text:
            raise McpError(f"Empty result content for tool {tool}")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Some tools may return a plain text notice instead of JSON.
            return {"text": text}
        if isinstance(data, dict):
            return data
        return {"result": data}


# ---------------------------------------------------------------------------
# Row builders (live data)
# ---------------------------------------------------------------------------


def _norm_upcoming_list(items: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(items, list):
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        split_src = item.get("나눠_시행")
        split: list[str] = []
        if isinstance(split_src, list):
            split = [d for d in (normalize_date(x) for x in split_src) if d]
        out.append(
            {
                "effectiveDate": normalize_date(item.get("시행일자")),
                "promulgationDate": normalize_date(item.get("공포일자")),
                "promulgationNumber": _clean_str(item.get("공포번호")),
                "amendmentType": _clean_str(item.get("제개정구분")),
                "mst": _clean_str(item.get("mst")),
                "splitEffectiveDates": split,
            }
        )
    return out


def build_law_row(
    query: str,
    search_payload: dict[str, Any],
    info_payload: dict[str, Any],
    matched_by: str,
    fetched_at: str,
    mock: bool = False,
) -> dict[str, Any]:
    """Build one 'law' row from search_law_name (+ chosen item) and get_law_info."""
    row = _blank_row("law", query, fetched_at, mock)
    info = info_payload or {}
    current = info.get("현행_시행본") if isinstance(info.get("현행_시행본"), dict) else {}
    reason = info.get("제개정이유") if isinstance(info.get("제개정이유"), dict) else {}

    name = _clean_str(info.get("법령명")) or _clean_str(search_payload.get("법령명"))
    row["matchedBy"] = matched_by
    row["lawName"] = name
    row["lawId"] = _clean_str(info.get("법령ID"))
    row["lawType"] = _clean_str(info.get("법종구분"))
    row["ministry"] = _clean_str(info.get("소관부처"))
    row["ministryPhone"] = _clean_str(info.get("전화번호"))

    departments: list[dict[str, Any]] = []
    for dept in info.get("담당부서") or []:
        if isinstance(dept, dict):
            departments.append(
                {
                    "name": _clean_str(dept.get("부서명")),
                    "phone": _clean_str(dept.get("연락처")),
                }
            )
    row["departments"] = departments

    row["effectiveDate"] = normalize_date(current.get("시행일자"))
    row["promulgationDate"] = normalize_date(current.get("공포일자"))
    row["promulgationNumber"] = _clean_str(current.get("공포번호"))
    row["amendmentType"] = _clean_str(current.get("제개정구분"))
    row["mst"] = _clean_str(current.get("mst")) or _clean_str(info.get("mst"))
    row["upcomingChanges"] = _norm_upcoming_list(info.get("시행예정"))
    row["latestAmendmentReason"] = _clean_str(reason.get("내용"))
    row["sourceUrl"] = _clean_str(info.get("출처"))
    return row


def _split_article_label(label: Any) -> tuple[str | None, str | None]:
    """Split '제43조의6(체불사업주 ...)' into ('제43조의6', '체불사업주 ...')."""
    text = _clean_str(label)
    if not text:
        return None, None
    m = re.match(r"^\s*(제\s*\d+\s*조(?:\s*의\s*\d+)?)\s*(?:\((.*)\))?\s*$", text)
    if not m:
        return text, None
    article = re.sub(r"\s+", "", m.group(1))
    title = (m.group(2) or "").strip() or None
    return article, title


def build_upcoming_change_rows(
    query: str,
    payload: dict[str, Any],
    fetched_at: str,
    mock: bool = False,
) -> list[dict[str, Any]]:
    """Build 'upcoming-change' rows from a get_upcoming_changes payload."""
    if not isinstance(payload, dict):
        return []
    if str(payload.get("결과") or "") != "시행예정 있음":
        return []
    comparison = payload.get("대비") if isinstance(payload.get("대비"), dict) else {}
    changes_src = comparison.get("변경조문") if isinstance(comparison.get("변경조문"), list) else []
    target = payload.get("대상") if isinstance(payload.get("대상"), dict) else {}
    summary = comparison.get("요약") if isinstance(comparison.get("요약"), dict) else {}
    counts = {
        "new": _to_int(summary.get("신설")) or 0,
        "amended": _to_int(summary.get("개정")) or 0,
        "deleted": _to_int(summary.get("삭제")) or 0,
    }
    method = _clean_str(comparison.get("방식"))
    source_url = _clean_str(payload.get("출처"))

    rows: list[dict[str, Any]] = []
    for change in changes_src:
        if not isinstance(change, dict):
            continue
        row = _blank_row("upcoming-change", query, fetched_at, mock)
        article, title = _split_article_label(change.get("조문"))
        row["lawName"] = _clean_str(payload.get("법령명"))
        row["lawId"] = _clean_str(payload.get("법령ID"))
        row["effectiveDate"] = normalize_date(target.get("시행일자"))
        row["promulgationDate"] = normalize_date(target.get("공포일자"))
        row["promulgationNumber"] = _clean_str(target.get("공포번호"))
        row["amendmentType"] = _clean_str(target.get("제개정구분"))
        row["mst"] = _clean_str(target.get("mst"))
        row["article"] = article
        row["articleTitle"] = title
        row["changeType"] = _clean_str(change.get("구분"))
        row["changeCounts"] = dict(counts)
        row["comparisonMethod"] = method
        parts = change.get("바뀐_부분") if isinstance(change.get("바뀐_부분"), list) else []
        change_items: list[dict[str, Any]] = []
        for part in parts:
            if not isinstance(part, dict):
                continue
            change_items.append(
                {
                    "type": _clean_str(part.get("구분")),
                    "location": _clean_str(part.get("위치")),
                    "old": part.get("구") if part.get("구") is not None else None,
                    "new": part.get("신") if part.get("신") is not None else None,
                }
            )
        row["changes"] = change_items
        row["text"] = _build_change_text(change, change_items)
        row["sourceUrl"] = source_url
        rows.append(row)
    return rows


def _build_change_text(change: dict[str, Any], change_items: list[dict[str, Any]]) -> str | None:
    new_only = change.get("신")
    if not change_items:
        if change.get("구분") == "신설" and new_only:
            return str(new_only)
        if change.get("구"):
            return str(change.get("구"))
        if new_only:
            return str(new_only)
        return None
    lines = []
    for item in change_items:
        loc = item.get("location") or ""
        old = item.get("old") or ""
        new = item.get("new") or ""
        if old and new:
            lines.append(f"[{loc}] {old} → {new}".strip())
        elif new:
            lines.append(f"[{loc}] {new}".strip())
        elif old:
            lines.append(f"[{loc}] {old} (삭제)".strip())
        elif loc:
            lines.append(f"[{loc}]".strip())
    return "\n".join(lines) or None


def build_article_row(
    query: str,
    citation: dict[str, Any],
    payload: dict[str, Any],
    fetched_at: str,
    mock: bool = False,
) -> dict[str, Any]:
    """Build one 'article' row from a get_article payload."""
    row = _blank_row("article", query, fetched_at, mock)
    body = _clean_str(payload.get("본문")) or ""
    paragraphs_raw = payload.get("항") if isinstance(payload.get("항"), list) else []
    paragraphs: list[dict[str, Any]] = []
    for para in paragraphs_raw:
        if isinstance(para, dict):
            paragraphs.append(
                {
                    "no": _clean_str(para.get("항번호")),
                    "text": str(para.get("내용") or "").strip(),
                }
            )
    lines = []
    if body:
        lines.append(body)
    for para in paragraphs:
        if para.get("text"):
            lines.append(str(para["text"]))
    text = "\n".join(lines).strip() or None

    branch = _clean_str(payload.get("가지번호"))
    row["lawName"] = _clean_str(payload.get("법령명")) or citation.get("lawName")
    row["article"] = _clean_str(payload.get("조문")) or _format_article_label(
        citation.get("articleNo"), citation.get("branch")
    )
    row["articleNo"] = _clean_str(payload.get("조문번호")) or (
        str(citation.get("articleNo")) if citation.get("articleNo") is not None else None
    )
    row["articleBranch"] = branch
    row["articleTitle"] = _clean_str(payload.get("제목"))
    row["text"] = text
    row["paragraphs"] = paragraphs
    row["effectiveDate"] = normalize_date(payload.get("시행일자") or payload.get("법령_시행일자"))
    row["sourceUrl"] = _clean_str(payload.get("출처"))
    return row


def _format_article_label(article_no: Any, branch: Any) -> str | None:
    if article_no is None:
        return None
    label = f"제{article_no}조"
    if branch:
        label += f"의{branch}"
    return label


def build_situation_rows(
    query: str,
    payload: dict[str, Any],
    max_results: int,
    fetched_at: str,
    mock: bool = False,
) -> list[dict[str, Any]]:
    """Build 'situation-result' rows from a search_situation payload."""
    results = payload.get("결과") if isinstance(payload.get("결과"), list) else []
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(results[:max_results], start=1):
        if not isinstance(item, dict):
            continue
        row = _blank_row("situation-result", query, fetched_at, mock)
        law_name = _clean_str(item.get("법령명"))
        article = _clean_str(item.get("조문"))
        row["rank"] = index
        row["lawName"] = law_name
        row["lawId"] = _clean_str(item.get("law_id"))
        row["article"] = article
        row["articleNo"] = _clean_str(item.get("조문번호"))
        row["articleBranch"] = _clean_str(item.get("가지번호"))
        row["articleTitle"] = _clean_str(item.get("조문제목"))
        row["effectiveDate"] = normalize_date(item.get("시행일자"))
        row["mst"] = _clean_str(item.get("mst"))
        row["excerpt"] = _clean_str(item.get("발췌"))
        row["sourceUrl"] = build_article_url(law_name, article)
        rows.append(row)
    return rows


def build_precedent_rows(
    query: str,
    payload: dict[str, Any],
    max_results: int,
    fetched_at: str,
    mock: bool = False,
) -> list[dict[str, Any]]:
    """Build 'precedent' rows from a search_precedent payload (no detail yet)."""
    results = payload.get("결과") if isinstance(payload.get("결과"), list) else []
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(results[:max_results], start=1):
        if not isinstance(item, dict):
            continue
        row = _blank_row("precedent", query, fetched_at, mock)
        prec_id = _clean_str(item.get("prec_id"))
        row["rank"] = index
        row["precId"] = prec_id
        row["caseNo"] = _clean_str(item.get("사건번호"))
        row["caseName"] = _clean_str(item.get("사건명"))
        row["decisionDate"] = normalize_date(item.get("선고일자"))
        row["court"] = _clean_str(item.get("법원명"))
        row["caseType"] = _clean_str(item.get("사건종류"))
        row["decisionType"] = _clean_str(item.get("판결유형"))
        row["precedentSource"] = _clean_str(item.get("데이터출처"))
        row["bodyAvailable"] = _clean_str(item.get("본문조회")) != "불가"
        row["sourceUrl"] = build_precedent_url(prec_id)
        rows.append(row)
    return rows


def apply_precedent_detail(row: dict[str, Any], detail: dict[str, Any]) -> None:
    """Merge a get_precedent payload into an existing precedent row (in place)."""
    if not isinstance(detail, dict):
        return
    row["summary"] = _clean_str(detail.get("판시사항"))
    row["holdings"] = _clean_str(detail.get("판결요지"))
    row["referencedLaws"] = _clean_str(detail.get("참조조문"))
    row["referencedPrecedents"] = _clean_str(detail.get("참조판례"))
    full_text = detail.get("판례내용")
    if isinstance(full_text, str) and full_text.strip():
        if len(full_text) > PRECEDENT_TEXT_LIMIT:
            row["text"] = full_text[:PRECEDENT_TEXT_LIMIT]
            row["textTruncated"] = True
        else:
            row["text"] = full_text.strip()
            row["textTruncated"] = False
    source_url = _clean_str(detail.get("출처"))
    if source_url:
        row["sourceUrl"] = source_url
    decision_date = normalize_date(detail.get("선고일자"))
    if decision_date:
        row["decisionDate"] = decision_date


# ---------------------------------------------------------------------------
# Mock data (deterministic, no network)
# ---------------------------------------------------------------------------


def mock_law_row(query: str, fetched_at: str) -> dict[str, Any]:
    row = _blank_row("law", query, fetched_at, True)
    row["matchedBy"] = "exact"
    row["lawName"] = query
    row["lawId"] = "MOCK-001"
    row["lawType"] = "가상 법률 (mock)"
    row["ministry"] = "Example Ministry (mock)"
    row["ministryPhone"] = "000-000-0000"
    row["departments"] = [{"name": "Mock Department", "phone": "000-000-0000"}]
    row["effectiveDate"] = "2026-01-01"
    row["promulgationDate"] = "2025-12-01"
    row["promulgationNumber"] = "00000"
    row["amendmentType"] = "일부개정"
    row["mst"] = "MOCK-MST-001"
    row["upcomingChanges"] = [
        {
            "effectiveDate": "2027-01-01",
            "promulgationDate": "2026-06-01",
            "promulgationNumber": "00001",
            "amendmentType": "일부개정",
            "mst": "MOCK-MST-002",
            "splitEffectiveDates": [],
        }
    ]
    row["latestAmendmentReason"] = (
        "[MOCK] Synthetic sample row for dry-run testing — not real legal text."
    )
    row["sourceUrl"] = None
    return row


def mock_upcoming_change_rows(query: str, fetched_at: str) -> list[dict[str, Any]]:
    row = _blank_row("upcoming-change", query, fetched_at, True)
    row["lawName"] = query
    row["lawId"] = "MOCK-001"
    row["effectiveDate"] = "2027-01-01"
    row["promulgationDate"] = "2026-06-01"
    row["promulgationNumber"] = "00001"
    row["amendmentType"] = "일부개정"
    row["mst"] = "MOCK-MST-002"
    row["article"] = "제1조"
    row["articleTitle"] = "목적 (mock)"
    row["changeType"] = "개정"
    row["changeCounts"] = {"new": 0, "amended": 1, "deleted": 0}
    row["comparisonMethod"] = "mock"
    row["changes"] = [
        {
            "type": "개정",
            "location": "제1항",
            "old": "[MOCK] old sample text",
            "new": "[MOCK] new sample text",
        }
    ]
    row["text"] = "[제1항] [MOCK] old sample text → [MOCK] new sample text"
    row["sourceUrl"] = None
    return [row]


def mock_article_row(query: str, citation: dict[str, Any], fetched_at: str) -> dict[str, Any]:
    row = _blank_row("article", query, fetched_at, True)
    law_name = citation.get("lawName") or query
    article_no = citation.get("articleNo")
    branch = citation.get("branch") or ""
    row["lawName"] = law_name
    row["article"] = _format_article_label(article_no, branch)
    row["articleNo"] = str(article_no) if article_no is not None else None
    row["articleBranch"] = branch or None
    row["articleTitle"] = "예시 조문 제목 (mock)"
    row["paragraphs"] = [
        {"no": "①", "text": "[MOCK] First paragraph of the synthetic sample article."},
        {"no": "②", "text": "[MOCK] Second paragraph of the synthetic sample article."},
    ]
    row["text"] = (
        f"{row['article']}(예시 조문 제목 (mock))\n"
        "[MOCK] First paragraph of the synthetic sample article.\n"
        "[MOCK] Second paragraph of the synthetic sample article."
    )
    row["effectiveDate"] = "2026-01-01"
    row["sourceUrl"] = None
    return row


def mock_situation_rows(query: str, max_results: int, fetched_at: str) -> list[dict[str, Any]]:
    rows = []
    for index in range(1, min(max_results, 3) + 1):
        row = _blank_row("situation-result", query, fetched_at, True)
        row["rank"] = index
        row["lawName"] = f"Example Act {index} (mock)"
        row["lawId"] = f"MOCK-{index:03d}"
        row["article"] = f"제{index}조"
        row["articleNo"] = str(index)
        row["articleTitle"] = f"예시 조문 제목 {index} (mock)"
        row["effectiveDate"] = "2026-01-01"
        row["mst"] = f"MOCK-MST-{index:03d}"
        row["excerpt"] = f"[MOCK] Synthetic provision excerpt #{index} for the query."
        row["sourceUrl"] = None
        rows.append(row)
    return rows


def mock_precedent_rows(
    query: str,
    max_results: int,
    include_detail: bool,
    fetched_at: str,
) -> list[dict[str, Any]]:
    rows = []
    for index in range(1, min(max_results, 2) + 1):
        row = _blank_row("precedent", query, fetched_at, True)
        row["rank"] = index
        row["precId"] = f"MOCK-PREC-{index}"
        row["caseNo"] = f"2026두{index:05d}"
        row["caseName"] = f"예시 사건명 {index} (mock)"
        row["decisionDate"] = "2026-01-15"
        row["court"] = "대법원 (mock)"
        row["caseType"] = "일반행정"
        row["decisionType"] = "판결"
        row["precedentSource"] = "mock"
        row["bodyAvailable"] = True
        row["sourceUrl"] = None
        if include_detail:
            row["summary"] = "[MOCK] Synthetic holding summary."
            row["holdings"] = "[MOCK] Synthetic holdings text."
            row["referencedLaws"] = "[MOCK] 근로기준법 제23조"
            row["referencedPrecedents"] = None
            row["text"] = "[MOCK] Synthetic judgment text sample."
            row["textTruncated"] = False
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Input parsing
# ---------------------------------------------------------------------------


def _string_list(input_data: dict[str, Any], name: str, limit: int) -> list[str]:
    raw = input_data.get(name)
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        raise InputError(f"'{name}' must be an array of strings.")
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        if item is None:
            continue
        if not isinstance(item, (str, int, float)):
            raise InputError(f"'{name}' must contain only strings.")
        text = str(item).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _as_bool(value: Any, name: str, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    raise InputError(f"'{name}' must be true or false.")


def _as_int(value: Any, name: str, default: int, minimum: int, maximum: int) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise InputError(f"'{name}' must be an integer.") from None
    if number < minimum or number > maximum:
        raise InputError(f"'{name}' must be between {minimum} and {maximum}.")
    return number


def _date_param(value: Any, name: str) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    iso = normalize_date(text)
    if not iso:
        raise InputError(f"'{name}' must be a date in YYYY-MM-DD format.")
    return iso.replace("-", "")


def parse_input(input_data: dict[str, Any], env: dict[str, str] | None = None) -> Options:
    if not isinstance(input_data, dict):
        raise InputError("Actor input must be a JSON object.")
    env = env if env is not None else dict(os.environ)

    options = Options(
        law_names=_string_list(input_data, "lawNames", MAX_LAW_NAMES),
        article_citations=_string_list(input_data, "articleCitations", MAX_ARTICLE_CITATIONS),
        situation_queries=_string_list(input_data, "situationQueries", MAX_SITUATION_QUERIES),
        precedent_queries=_string_list(input_data, "precedentQueries", MAX_PRECEDENT_QUERIES),
        max_results_per_query=_as_int(
            input_data.get("maxResultsPerQuery"),
            "maxResultsPerQuery",
            DEFAULT_MAX_RESULTS,
            1,
            MAX_RESULTS_LIMIT,
        ),
        include_upcoming_changes=_as_bool(
            input_data.get("includeUpcomingChanges"), "includeUpcomingChanges", False
        ),
        include_precedent_detail=_as_bool(
            input_data.get("includePrecedentDetail"), "includePrecedentDetail", False
        ),
        precedent_search_in=str(input_data.get("precedentSearchIn") or "caseName").strip(),
        precedent_court=(str(input_data.get("precedentCourt")).strip() or None)
        if input_data.get("precedentCourt") is not None
        else None,
        precedent_date_from=_date_param(input_data.get("precedentDateFrom"), "precedentDateFrom"),
        precedent_date_to=_date_param(input_data.get("precedentDateTo"), "precedentDateTo"),
        mode=str(input_data.get("mode") or "live").strip().lower(),
        request_delay_ms=_as_int(
            input_data.get("requestDelayMs"),
            "requestDelayMs",
            DEFAULT_REQUEST_DELAY_MS,
            0,
            REQUEST_DELAY_MAX_MS,
        ),
        max_retries=_as_int(
            input_data.get("maxRetries"),
            "maxRetries",
            DEFAULT_MAX_RETRIES,
            0,
            MAX_RETRIES_LIMIT,
        ),
    )

    if options.mode not in ("live", "mock"):
        raise InputError("'mode' must be 'live' or 'mock'.")
    if options.precedent_search_in not in ("caseName", "fullText"):
        raise InputError("'precedentSearchIn' must be 'caseName' or 'fullText'.")
    if (
        options.precedent_date_from
        and options.precedent_date_to
        and options.precedent_date_from > options.precedent_date_to
    ):
        raise InputError("'precedentDateFrom' must be on or before 'precedentDateTo'.")

    if not options.has_queries():
        if options.mode == "live":
            raise InputError(
                "Provide at least one query: lawNames, articleCitations, situationQueries or "
                "precedentQueries. Use mode 'mock' to try the form without real queries."
            )
        options.law_names = list(MOCK_DEFAULT_LAW_NAMES)
        options.article_citations = list(MOCK_DEFAULT_ARTICLE_CITATIONS)
        options.situation_queries = list(MOCK_DEFAULT_SITUATION_QUERIES)
        options.precedent_queries = list(MOCK_DEFAULT_PRECEDENT_QUERIES)

    return options


# ---------------------------------------------------------------------------
# Collection pipeline
# ---------------------------------------------------------------------------


def _record_error(state: dict[str, Any], kind: str, query: str, message: str) -> None:
    state["errorCount"] += 1
    if len(state["errors"]) < MAX_ERROR_SAMPLES:
        state["errors"].append({"type": kind, "query": query, "error": str(message)[:400]})


def _new_stats(options: Options) -> dict[str, Any]:
    return {
        "queries": {
            "lawNames": len(options.law_names),
            "articleCitations": len(options.article_citations),
            "situationQueries": len(options.situation_queries),
            "precedentQueries": len(options.precedent_queries),
        },
        "rowsByType": {row_type: 0 for row_type in ROW_TYPES},
        "rowsPushed": 0,
        "apiCalls": 0,
        "httpAttempts": 0,
        "emptyQueries": 0,
        "errorCount": 0,
        "errors": [],
    }


def _count_rows(stats: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    for row in rows:
        row_type = row.get("rowType")
        if row_type in stats["rowsByType"]:
            stats["rowsByType"][row_type] += 1


def collect_research(
    options: Options,
    *,
    client: LawMcpClient | None,
    fetched_at: str,
    mock: bool,
    log: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run all requested research and return (rows, stats)."""
    log = log or (lambda _msg: None)
    stats = _new_stats(options)
    rows: list[dict[str, Any]] = []
    state = {"errorCount": 0, "errors": []}

    if mock:
        rows.extend(_collect_mock(options, fetched_at))
        stats["errorCount"] = state["errorCount"]
        stats["errors"] = state["errors"]
        _count_rows(stats, rows)
        return rows, stats

    assert client is not None

    # 1) Law cards (+ optional upcoming changes)
    for name in options.law_names:
        try:
            search_payload = client.call_tool("search_law_name", {"query": name, "display": 20})
            results = search_payload.get("결과") if isinstance(search_payload.get("결과"), list) else []
            picked = pick_law_match(name, [r for r in results if isinstance(r, dict)])
            if picked is None:
                stats["emptyQueries"] += 1
                _record_error(state, "law", name, "no law matched the name (search_law_name returned 0 results)")
                continue
            item, matched_by = picked
            info_args: dict[str, Any] = {}
            if _clean_str(item.get("MST")):
                info_args["mst"] = _clean_str(item.get("MST"))
            elif _clean_str(item.get("법령명")):
                info_args["law_name"] = _clean_str(item.get("법령명"))
            else:
                raise McpToolError("search result has neither MST nor 법령명")
            info_payload = client.call_tool("get_law_info", info_args)
            law_row = build_law_row(name, search_payload, info_payload, matched_by, fetched_at, mock=False)
            rows.append(law_row)

            if options.include_upcoming_changes:
                try:
                    # Use the canonical law name so the MCP targets the EARLIEST scheduled
                    # version (passing the current mst would target that promulgation's
                    # next split date instead).
                    canonical = _clean_str(law_row.get("lawName"))
                    upcoming_args = {"law_name": canonical} if canonical else info_args
                    upcoming_payload = client.call_tool("get_upcoming_changes", upcoming_args)
                    rows.extend(
                        build_upcoming_change_rows(name, upcoming_payload, fetched_at, mock=False)
                    )
                except McpError as error:
                    _record_error(state, "upcoming-change", name, str(error))
        except McpError as error:
            _record_error(state, "law", name, str(error))
        except Exception as error:  # pragma: no cover - defensive
            _record_error(state, "law", name, f"unexpected: {error!r}")

    # 2) Article citations
    for citation_text in options.article_citations:
        citation = parse_citation(citation_text)
        if citation is None:
            _record_error(
                state,
                "article",
                citation_text,
                "could not parse citation; expected '<law name> 제N조[의M]' e.g. '근로기준법 제23조'",
            )
            continue
        args: dict[str, Any] = {"law_name": citation["lawName"], "no": citation["articleNo"]}
        if citation["branch"]:
            args["branch"] = citation["branch"]
        try:
            payload = client.call_tool("get_article", args)
            if str(payload.get("결과") or "") == "없음":
                stats["emptyQueries"] += 1
                _record_error(
                    state,
                    "article",
                    citation_text,
                    str(payload.get("안내") or "article not found in this law"),
                )
                continue
            rows.append(build_article_row(citation_text, citation, payload, fetched_at, mock=False))
        except McpError as error:
            _record_error(state, "article", citation_text, str(error))
        except Exception as error:  # pragma: no cover - defensive
            _record_error(state, "article", citation_text, f"unexpected: {error!r}")

    # 3) Situation queries (semantic search over provisions)
    for query in options.situation_queries:
        try:
            payload = client.call_tool("search_situation", {"query": query})
            new_rows = build_situation_rows(
                query, payload, options.max_results_per_query, fetched_at, mock=False
            )
            if not new_rows:
                stats["emptyQueries"] += 1
            rows.extend(new_rows)
        except McpError as error:
            _record_error(state, "situation", query, str(error))
        except Exception as error:  # pragma: no cover - defensive
            _record_error(state, "situation", query, f"unexpected: {error!r}")

    # 4) Precedent queries
    for query in options.precedent_queries:
        args = {"query": query, "display": options.max_results_per_query}
        if options.precedent_search_in == "fullText":
            args["full_text"] = True
        if options.precedent_court:
            args["court"] = options.precedent_court
        if options.precedent_date_from:
            args["date_from"] = options.precedent_date_from
        if options.precedent_date_to:
            args["date_to"] = options.precedent_date_to
        try:
            payload = client.call_tool("search_precedent", args)
            prec_rows = build_precedent_rows(
                query, payload, options.max_results_per_query, fetched_at, mock=False
            )
            if not prec_rows:
                stats["emptyQueries"] += 1
            if options.include_precedent_detail:
                for prec_row in prec_rows:
                    if prec_row.get("bodyAvailable") is False or not prec_row.get("precId"):
                        continue
                    try:
                        detail = client.call_tool("get_precedent", {"prec_id": prec_row["precId"]})
                        apply_precedent_detail(prec_row, detail)
                    except McpError as error:
                        _record_error(state, "precedent-detail", query, str(error))
            rows.extend(prec_rows)
        except McpError as error:
            _record_error(state, "precedent", query, str(error))
        except Exception as error:  # pragma: no cover - defensive
            _record_error(state, "precedent", query, f"unexpected: {error!r}")

    stats["errorCount"] = state["errorCount"]
    stats["errors"] = state["errors"]
    stats["apiCalls"] = getattr(client, "api_calls", 0)
    stats["httpAttempts"] = getattr(client, "http_attempts", 0)
    _count_rows(stats, rows)
    log(
        f"Collected {len(rows)} row(s) with {stats['apiCalls']} MCP call(s), "
        f"{stats['errorCount']} error(s)."
    )
    return rows, stats


def _collect_mock(options: Options, fetched_at: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in options.law_names:
        rows.append(mock_law_row(name, fetched_at))
        if options.include_upcoming_changes:
            rows.extend(mock_upcoming_change_rows(name, fetched_at))
    for text in options.article_citations:
        citation = parse_citation(text)
        if citation is None:
            citation = {"lawName": text, "articleNo": 0, "branch": ""}
        rows.append(mock_article_row(text, citation, fetched_at))
    for query in options.situation_queries:
        rows.extend(mock_situation_rows(query, options.max_results_per_query, fetched_at))
    for query in options.precedent_queries:
        rows.extend(
            mock_precedent_rows(
                query,
                options.max_results_per_query,
                options.include_precedent_detail,
                fetched_at,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


def options_snapshot(options: Options) -> dict[str, Any]:
    return {
        "lawNames": len(options.law_names),
        "articleCitations": len(options.article_citations),
        "situationQueries": len(options.situation_queries),
        "precedentQueries": len(options.precedent_queries),
        "maxResultsPerQuery": options.max_results_per_query,
        "includeUpcomingChanges": options.include_upcoming_changes,
        "includePrecedentDetail": options.include_precedent_detail,
        "precedentSearchIn": options.precedent_search_in,
        "precedentCourt": options.precedent_court,
        "precedentDateFrom": options.precedent_date_from,
        "precedentDateTo": options.precedent_date_to,
        "mode": options.mode,
        "requestDelayMs": options.request_delay_ms,
        "maxRetries": options.max_retries,
    }


def summarize_rows(
    rows: list[dict[str, Any]],
    *,
    stats: dict[str, Any],
    mode: str,
    started_at: str,
    finished_at: str,
    options: Options,
) -> dict[str, Any]:
    counts = {row_type: 0 for row_type in ROW_TYPES}
    for row in rows:
        row_type = row.get("rowType")
        if row_type:
            counts[row_type] = counts.get(row_type, 0) + 1
    return {
        "actor": "korean-law-research",
        "mode": mode,
        "startedAt": started_at,
        "finishedAt": finished_at,
        "stats": {
            **stats,
            "rowsPushed": len(rows),
            "rowsByType": counts,
        },
        "options": options_snapshot(options),
        "attribution": SOURCE_DISCLAIMER,
    }
