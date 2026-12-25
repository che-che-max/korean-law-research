"""Unit tests for src/core.py (standard library only, no network)."""

from __future__ import annotations

import json
import os
import sys
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src import core  # noqa: E402
from src.core import (  # noqa: E402
    DATA_SOURCE_LIVE,
    DATA_SOURCE_MOCK,
    InputError,
    LawMcpClient,
    McpError,
    McpToolError,
    Options,
    apply_precedent_detail,
    build_article_row,
    build_article_url,
    build_law_row,
    build_precedent_rows,
    build_precedent_url,
    build_situation_rows,
    build_upcoming_change_rows,
    collect_research,
    mock_article_row,
    mock_law_row,
    mock_precedent_rows,
    mock_situation_rows,
    mock_upcoming_change_rows,
    normalize_date,
    options_snapshot,
    parse_citation,
    parse_input,
    pick_law_match,
    summarize_rows,
    utc_now_iso,
)

FETCHED_AT = "2026-12-25T01:40:00.000Z"


def search_law_payload():
    return {
        "query": "근로기준법",
        "총건수": "3",
        "page": 1,
        "결과": [
            {
                "MST": "286771",
                "법령명": "근로기준법",
                "시행일자": "20261210",
                "ef_yd": "20261210",
                "공포일자": "20260609",
                "법령구분": "법률",
                "소관부처": "고용노동부",
                "제개정": "일부개정",
            },
            {
                "MST": "292661",
                "법령명": "근로기준법 시행규칙",
                "시행일자": "20261208",
                "ef_yd": "20261208",
                "공포일자": "20261208",
                "법령구분": "고용노동부령",
                "소관부처": "고용노동부",
                "제개정": "일부개정",
            },
        ],
    }


def law_info_payload():
    return {
        "안내": "공포됐지만 아직 시행되지 않은 개정이 있다(시행예정). ...",
        "법령명": "근로기준법",
        "법령ID": "001872",
        "법종구분": "법률",
        "소관부처": "고용노동부",
        "전화번호": "044-202-7973",
        "담당부서": [
            {"부서명": "임금근로시간정책과 - 휴일, 연차휴가, 유연근로시간제", "연락처": "044-202-7973"},
            {"부서명": "근로기준정책과 - 해고, 취업규칙, 기타", "연락처": "044-202-7534"},
        ],
        "현행_시행본": {
            "시행일자": "20261210",
            "공포일자": "20260609",
            "공포번호": "21784",
            "제개정구분": "일부개정",
            "mst": "286771",
            "ef_yd": "20261210",
        },
        "시행예정": [
            {
                "시행일자": "20270101",
                "공포일자": "20260407",
                "공포번호": "21533",
                "제개정구분": "일부개정",
                "mst": "285279",
                "ef_yd": "20270101",
                "나눠_시행": ["20261008", "20261208", "20270101"],
            }
        ],
        "제개정이유": {
            "공포일자": "20260609",
            "공포번호": "21784",
            "제개정구분": "일부개정",
            "시행일자": "20270610",
            "상태": "아직 시행 전(시행예정)",
            "내용": "[일부개정]\n◇ 개정이유 및 주요내용\n근로시간이 4시간인 경우 ...",
        },
        "출처": "https://www.law.go.kr/LSW/lsInfoP.do?lsId=001872",
    }


def article_payload():
    return {
        "법령명": "근로기준법",
        "법령_시행일자": "20261210",
        "조문": "제23조",
        "조문번호": "23",
        "가지번호": "",
        "제목": "해고 등의 제한",
        "본문": "제23조(해고 등의 제한)",
        "항": [
            {"항번호": "①", "내용": "① 사용자는 근로자에게 정당한 이유 없이 해고, ..."},
            {"항번호": "②", "내용": "② 사용자는 근로자가 업무상 부상 또는 질병의 요양을 ..."},
        ],
        "시행일자": "20261210",
        "참고자료": "",
        "출처": "https://www.law.go.kr/법령/근로기준법/제23조",
    }


def situation_payload():
    return {
        "query": "회사가 갑자기 그만두라고 해요",
        "terms": None,
        "검색방식": "의미검색",
        "count": 3,
        "결과": [
            {
                "법령명": "고용보험법",
                "조문": "제58조",
                "조문제목": "이직 사유에 따른 수급자격의 제한",
                "law_id": "001761",
                "조문번호": 58,
                "가지번호": "",
                "시행일자": "20260918",
                "ef_yd": "20260918",
                "mst": "284449",
                "발췌": "제58조(이직 사유에 따른 수급자격의 제한) ...",
            },
            {
                "법령명": "변호사법",
                "조문": "제46조",
                "조문제목": "구성원의 탈퇴",
                "law_id": "001708",
                "조문번호": 46,
                "가지번호": "",
                "시행일자": "20261002",
                "ef_yd": "20261002",
                "mst": "290789",
                "발췌": "제46조(구성원의 탈퇴) ...",
            },
            {
                "법령명": "근로기준법",
                "조문": "제76조의3",
                "조문제목": "직장 내 괴롭힘 발생 시 조치",
                "law_id": "001872",
                "조문번호": 76,
                "가지번호": "3",
                "시행일자": "20261210",
                "ef_yd": "20261210",
                "mst": "286771",
                "발췌": "제76조의3(직장 내 괴롭힘 발생 시 조치) ...",
            },
        ],
    }


def precedent_payload():
    return {
        "query": "부당해고",
        "검색방식": "사건명",
        "조건": {},
        "총건수": "410",
        "page": 1,
        "결과": [
            {
                "prec_id": "630277",
                "사건번호": "2025두32673",
                "사건명": "부당해고구제재심판정취소",
                "선고일자": "20260812",
                "법원명": "대법원",
                "사건종류": "일반행정",
                "판결유형": "판결",
                "데이터출처": "대법원",
            },
            {
                "prec_id": "617999",
                "사건번호": "서울행정법원-2025-구합-53785",
                "사건명": "부당해고구제신청 절차 중 회사와 화해가 성립하여 수령한 화해합의금은 기타소득 중 사례금에 해당함",
                "선고일자": "20260115",
                "법원명": "서울행정법원",
                "사건종류": "일반행정",
                "판결유형": None,
                "데이터출처": "국세법령정보시스템",
                "본문조회": "불가",
            },
        ],
    }


def precedent_detail_payload():
    return {
        "prec_id": "630277",
        "사건명": "부당해고구제재심판정취소",
        "사건번호": "2025두32673",
        "선고일자": "20260812",
        "법원명": "대법원",
        "사건종류": "일반행정",
        "판결유형": "판결",
        "판시사항": "[1] 근로계약 당사자 사이에 ...",
        "판결요지": None,
        "참조조문": "[1] 근로기준법 제23조",
        "참조판례": "[1] 대법원 2023. 6. 29. 선고 2018두62492 판결",
        "출처": "https://www.law.go.kr/LSW/precInfoP.do?precSeq=630277",
        "판례내용": "【원고, 피상고인】 주식회사 ○○교통 ...",
    }


def upcoming_payload():
    return {
        "결과": "시행예정 있음",
        "법령명": "근로기준법",
        "법령ID": "001872",
        "현행_시행본": {"시행일자": "20261210", "공포일자": "20260609", "공포번호": "21784", "제개정구분": "일부개정", "mst": "286771", "ef_yd": "20261210"},
        "시행예정": [],
        "대상": {
            "시행일자": "20270101",
            "공포일자": "20260407",
            "공포번호": "21533",
            "제개정구분": "일부개정",
            "mst": "285279",
            "ef_yd": "20270101",
        },
        "대비": {
            "방식": "조 단위 대조(분리시행)",
            "기준": {"시행일자": "20261210"},
            "요약": {"신설": 1, "개정": 1, "삭제": 0},
            "변경조문": [
                {
                    "구분": "개정",
                    "조문": "제43조의6(체불사업주 명단공개 등을 위한 자료제공 등의 요청)",
                    "바뀐_부분": [
                        {"구분": "개정", "위치": "제1항제4호", "구": "4. 근로복지공단에 임금등이 ...", "신": "4. 근로복지공단에 ..."}
                    ],
                },
                {
                    "구분": "신설",
                    "조문": "제44조의4(도급 사업에서 임금비용의 구분지급)",
                    "신": "제44조의4(도급 사업에서 임금비용의 구분지급)\n① 다음 각 호의 ...",
                },
            ],
        },
        "출처": "https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=285279&efYd=20270101",
    }


class FakeClient:
    """Deterministic fake for LawMcpClient used by collection tests."""

    def __init__(self, responses=None, errors=None):
        self.calls = []
        self.api_calls = 0
        self.http_attempts = 0
        self.responses = responses or {}
        self.errors = errors or {}

    def call_tool(self, tool, arguments=None):
        arguments = arguments or {}
        self.calls.append((tool, arguments))
        self.api_calls += 1
        self.http_attempts += 1
        if tool in self.errors:
            item = self.errors[tool]
            if callable(item):
                out = item(arguments)
                if isinstance(out, BaseException):
                    raise out
                if out is not None:
                    return out
            else:
                raise item
        handler = self.responses.get(tool)
        if callable(handler):
            return handler(arguments)
        return handler if handler is not None else {}


def default_fake_client():
    return FakeClient(
        responses={
            "search_law_name": search_law_payload(),
            "get_law_info": law_info_payload(),
            "get_article": article_payload(),
            "search_situation": situation_payload(),
            "search_precedent": precedent_payload(),
            "get_precedent": precedent_detail_payload(),
            "get_upcoming_changes": upcoming_payload(),
        }
    )


class TestNormalizeDate(unittest.TestCase):
    def test_compact_date(self):
        self.assertEqual(normalize_date("20261210"), "2026-12-10")

    def test_iso_date(self):
        self.assertEqual(normalize_date("2026-12-10"), "2026-12-10")

    def test_empty(self):
        self.assertIsNone(normalize_date(""))

    def test_none(self):
        self.assertIsNone(normalize_date(None))

    def test_letters(self):
        self.assertIsNone(normalize_date("2026ab10"))

    def test_short(self):
        self.assertIsNone(normalize_date("2026121"))

    def test_slashes(self):
        self.assertIsNone(normalize_date("2026/12/10"))

    def test_whitespace_only(self):
        self.assertIsNone(normalize_date(" "))

    def test_invalid_month(self):
        self.assertIsNone(normalize_date("20261310"))

    def test_invalid_day(self):
        self.assertIsNone(normalize_date("20260230"))

    def test_strips_whitespace(self):
        self.assertEqual(normalize_date(" 20261210 "), "2026-12-10")

    def test_int_input(self):
        self.assertEqual(normalize_date(20261210), "2026-12-10")


class TestParseCitation(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(parse_citation("근로기준법 제23조"), {"lawName": "근로기준법", "articleNo": 23, "branch": ""})

    def test_branch(self):
        self.assertEqual(parse_citation("근로기준법 제76조의3"), {"lawName": "근로기준법", "articleNo": 76, "branch": "3"})

    def test_branch_with_space(self):
        self.assertEqual(parse_citation("근로기준법 제23조의 2"), {"lawName": "근로기준법", "articleNo": 23, "branch": "2"})

    def test_empty(self):
        self.assertIsNone(parse_citation(""))

    def test_no_article(self):
        self.assertIsNone(parse_citation("근로기준법"))

    def test_article_without_law(self):
        self.assertIsNone(parse_citation("제23조"))

    def test_dangling_ui(self):
        self.assertIsNone(parse_citation("근로기준법 제23조의"))

    def test_zero_article(self):
        self.assertIsNone(parse_citation("근로기준법 제0조"))

    def test_leading_zero(self):
        self.assertEqual(parse_citation("근로기준법 제023조"), {"lawName": "근로기준법", "articleNo": 23, "branch": ""})

    def test_law_name_with_digits(self):
        text = "4·16세월호참사 피해구제 및 지원 등을 위한 특별법 제1조"
        self.assertEqual(parse_citation(text), {"lawName": "4·16세월호참사 피해구제 및 지원 등을 위한 특별법", "articleNo": 1, "branch": ""})

    def test_other_law(self):
        self.assertEqual(parse_citation("주차장법 제9조의2"), {"lawName": "주차장법", "articleNo": 9, "branch": "2"})

    def test_public_office_law(self):
        self.assertEqual(parse_citation("개인정보 보호법 제15조"), {"lawName": "개인정보 보호법", "articleNo": 15, "branch": ""})

    def test_without_je(self):
        self.assertEqual(parse_citation("근로기준법 23조"), {"lawName": "근로기준법", "articleNo": 23, "branch": ""})

    def test_paragraph_suffix_allowed(self):
        self.assertEqual(parse_citation("근로기준법 제23조 제1항"), {"lawName": "근로기준법", "articleNo": 23, "branch": ""})

    def test_parenthesized_title_suffix(self):
        self.assertEqual(parse_citation("근로기준법 제23조(해고 등의 제한)"), {"lawName": "근로기준법", "articleNo": 23, "branch": ""})

    def test_unknown_suffix_rejected(self):
        self.assertIsNone(parse_citation("근로기준법 제23조 관련 판례"))

    def test_two_articles_ambiguous(self):
        self.assertIsNone(parse_citation("민법 제1조 제2조"))

    def test_fullwidth_digits(self):
        self.assertEqual(parse_citation("근로기준법 제２３조"), {"lawName": "근로기준법", "articleNo": 23, "branch": ""})

    def test_non_string(self):
        self.assertIsNone(parse_citation(None))
        self.assertIsNone(parse_citation(123))

    def test_negative_number(self):
        self.assertIsNone(parse_citation("근로기준법 제-5조"))

    def test_dot_letter_suffix(self):
        self.assertIsNone(parse_citation("근로기준법 제23조."))

    def test_extra_whitespace(self):
        self.assertEqual(parse_citation("  근로기준법   제 23 조  "), {"lawName": "근로기준법", "articleNo": 23, "branch": ""})


class TestUrlHelpers(unittest.TestCase):
    def test_article_url_is_percent_encoded(self):
        url = build_article_url("근로기준법", "제23조")
        self.assertTrue(url.startswith("https://www.law.go.kr/"))
        self.assertIn("%EA%B7%BC%EB%A1%9C%EA%B8%B0%EC%A4%80%EB%B2%95", url)
        self.assertIn("%EC%A0%9C23%EC%A1%B0", url)

    def test_article_url_missing(self):
        self.assertIsNone(build_article_url("", "제1조"))
        self.assertIsNone(build_article_url("민법", None))

    def test_precedent_url(self):
        self.assertEqual(build_precedent_url("630277"), "https://www.law.go.kr/LSW/precInfoP.do?precSeq=630277")

    def test_precedent_url_missing(self):
        self.assertIsNone(build_precedent_url(None))
        self.assertIsNone(build_precedent_url(" "))


class TestPickLawMatch(unittest.TestCase):
    def test_exact(self):
        item, matched = pick_law_match("근로기준법", search_law_payload()["결과"])
        self.assertEqual(matched, "exact")
        self.assertEqual(item["MST"], "286771")

    def test_alias(self):
        results = [{"MST": "290001", "법령명": "정보통신망 이용촉진 및 정보보호 등에 관한 법률", "약칭": "정보통신망법"}]
        item, matched = pick_law_match("정보통신망법", results)
        self.assertEqual(matched, "alias")
        self.assertEqual(item["MST"], "290001")

    def test_partial_falls_back_to_first(self):
        results = [{"MST": "1", "법령명": "주차장법"}, {"MST": "2", "법령명": "주차장법 시행령"}]
        item, matched = pick_law_match("주차장", results)
        self.assertEqual(matched, "partial")
        self.assertEqual(item["MST"], "1")

    def test_whitespace_insensitive(self):
        results = [{"MST": "1", "법령명": "개인정보 보호법"}]
        item, matched = pick_law_match("개인정보보호법", results)
        self.assertEqual(matched, "exact")

    def test_empty(self):
        self.assertIsNone(pick_law_match("민법", []))


class TestBuildLawRow(unittest.TestCase):
    def setUp(self):
        self.row = build_law_row("근로기준법", search_law_payload(), law_info_payload(), "exact", FETCHED_AT)

    def test_core_fields(self):
        self.assertEqual(self.row["rowType"], "law")
        self.assertEqual(self.row["query"], "근로기준법")
        self.assertEqual(self.row["lawName"], "근로기준법")
        self.assertEqual(self.row["lawId"], "001872")
        self.assertEqual(self.row["lawType"], "법률")
        self.assertEqual(self.row["ministry"], "고용노동부")
        self.assertEqual(self.row["ministryPhone"], "044-202-7973")
        self.assertEqual(self.row["effectiveDate"], "2026-12-10")
        self.assertEqual(self.row["promulgationDate"], "2026-06-09")
        self.assertEqual(self.row["promulgationNumber"], "21784")
        self.assertEqual(self.row["amendmentType"], "일부개정")
        self.assertEqual(self.row["mst"], "286771")
        self.assertEqual(self.row["matchedBy"], "exact")
        self.assertEqual(self.row["dataSource"], DATA_SOURCE_LIVE)
        self.assertFalse(self.row["mock"])
        self.assertEqual(self.row["fetchedAt"], FETCHED_AT)

    def test_departments(self):
        self.assertEqual(len(self.row["departments"]), 2)
        self.assertEqual(self.row["departments"][0]["phone"], "044-202-7973")

    def test_upcoming_changes(self):
        self.assertEqual(len(self.row["upcomingChanges"]), 1)
        change = self.row["upcomingChanges"][0]
        self.assertEqual(change["effectiveDate"], "2027-01-01")
        self.assertEqual(change["promulgationDate"], "2026-04-07")
        self.assertEqual(change["splitEffectiveDates"], ["2026-10-08", "2026-12-08", "2027-01-01"])

    def test_latest_reason(self):
        self.assertIn("개정이유", self.row["latestAmendmentReason"])

    def test_source_url(self):
        self.assertEqual(self.row["sourceUrl"], "https://www.law.go.kr/LSW/lsInfoP.do?lsId=001872")

    def test_missing_departments(self):
        info = law_info_payload()
        del info["담당부서"]
        row = build_law_row("근로기준법", search_law_payload(), info, "exact", FETCHED_AT)
        self.assertEqual(row["departments"], [])

    def test_missing_upcoming(self):
        info = law_info_payload()
        del info["시행예정"]
        row = build_law_row("근로기준법", search_law_payload(), info, "exact", FETCHED_AT)
        self.assertEqual(row["upcomingChanges"], [])

    def test_empty_info_does_not_crash(self):
        row = build_law_row("근로기준법", search_law_payload(), {}, "partial", FETCHED_AT)
        self.assertIsNone(row["lawId"])
        self.assertIsNone(row["effectiveDate"])
        self.assertEqual(row["upcomingChanges"], [])

    def test_mock_flag(self):
        row = build_law_row("근로기준법", {}, {}, "exact", FETCHED_AT, mock=True)
        self.assertTrue(row["mock"])
        self.assertEqual(row["dataSource"], DATA_SOURCE_MOCK)

    def test_all_row_fields_present(self):
        for name in core.ROW_FIELDS:
            self.assertIn(name, self.row)


class TestBuildArticleRow(unittest.TestCase):
    def setUp(self):
        self.citation = {"lawName": "근로기준법", "articleNo": 23, "branch": ""}
        self.row = build_article_row("근로기준법 제23조", self.citation, article_payload(), FETCHED_AT)

    def test_fields(self):
        self.assertEqual(self.row["rowType"], "article")
        self.assertEqual(self.row["lawName"], "근로기준법")
        self.assertEqual(self.row["article"], "제23조")
        self.assertEqual(self.row["articleNo"], "23")
        self.assertIsNone(self.row["articleBranch"])
        self.assertEqual(self.row["articleTitle"], "해고 등의 제한")
        self.assertEqual(self.row["effectiveDate"], "2026-12-10")
        self.assertEqual(self.row["sourceUrl"], "https://www.law.go.kr/법령/근로기준법/제23조")

    def test_text_contains_body_and_paragraphs(self):
        text = self.row["text"]
        self.assertTrue(text.startswith("제23조(해고 등의 제한)"))
        self.assertIn("① 사용자는", text)
        self.assertIn("② 사용자는", text)
        self.assertEqual(text.count("\n"), 2)

    def test_paragraphs(self):
        self.assertEqual(len(self.row["paragraphs"]), 2)
        self.assertEqual(self.row["paragraphs"][0]["no"], "①")

    def test_no_paragraphs(self):
        payload = article_payload()
        del payload["항"]
        row = build_article_row("근로기준법 제23조", self.citation, payload, FETCHED_AT)
        self.assertEqual(row["paragraphs"], [])
        self.assertEqual(row["text"], "제23조(해고 등의 제한)")

    def test_branch_article(self):
        payload = article_payload()
        payload["조문"] = "제76조의3"
        payload["조문번호"] = "76"
        payload["가지번호"] = "3"
        row = build_article_row("근로기준법 제76조의3", {"lawName": "근로기준법", "articleNo": 76, "branch": "3"}, payload, FETCHED_AT)
        self.assertEqual(row["articleBranch"], "3")
        self.assertEqual(row["articleNo"], "76")

    def test_empty_payload_falls_back_to_citation(self):
        row = build_article_row("근로기준법 제23조", self.citation, {}, FETCHED_AT)
        self.assertEqual(row["lawName"], "근로기준법")
        self.assertEqual(row["article"], "제23조")
        self.assertEqual(row["articleNo"], "23")


class TestBuildUpcomingChangeRows(unittest.TestCase):
    def test_rows(self):
        rows = build_upcoming_change_rows("근로기준법", upcoming_payload(), FETCHED_AT)
        self.assertEqual(len(rows), 2)
        first = rows[0]
        self.assertEqual(first["rowType"], "upcoming-change")
        self.assertEqual(first["lawName"], "근로기준법")
        self.assertEqual(first["effectiveDate"], "2027-01-01")
        self.assertEqual(first["changeType"], "개정")
        self.assertEqual(first["article"], "제43조의6")
        self.assertEqual(first["articleTitle"], "체불사업주 명단공개 등을 위한 자료제공 등의 요청")
        self.assertEqual(first["changeCounts"], {"new": 1, "amended": 1, "deleted": 0})
        self.assertEqual(first["comparisonMethod"], "조 단위 대조(분리시행)")
        self.assertEqual(len(first["changes"]), 1)
        self.assertEqual(first["changes"][0]["location"], "제1항제4호")
        self.assertIn("→", first["text"])
        self.assertEqual(first["sourceUrl"], "https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=285279&efYd=20270101")

    def test_new_article_text(self):
        rows = build_upcoming_change_rows("근로기준법", upcoming_payload(), FETCHED_AT)
        second = rows[1]
        self.assertEqual(second["changeType"], "신설")
        self.assertEqual(second["article"], "제44조의4")
        self.assertEqual(second["changes"], [])
        self.assertTrue(second["text"].startswith("제44조의4"))

    def test_no_upcoming(self):
        payload = {"결과": "시행예정 없음", "법령명": "주차장법", "시행예정": []}
        self.assertEqual(build_upcoming_change_rows("주차장법", payload, FETCHED_AT), [])

    def test_missing_result(self):
        self.assertEqual(build_upcoming_change_rows("x", {}, FETCHED_AT), [])

    def test_empty_changes(self):
        payload = upcoming_payload()
        payload["대비"]["변경조문"] = []
        self.assertEqual(build_upcoming_change_rows("근로기준법", payload, FETCHED_AT), [])


class TestBuildSituationRows(unittest.TestCase):
    def test_default_limit(self):
        rows = build_situation_rows("회사가 갑자기 그만두라고 해요", situation_payload(), 5, FETCHED_AT)
        self.assertEqual(len(rows), 3)
        self.assertEqual([r["rank"] for r in rows], [1, 2, 3])
        self.assertEqual(rows[0]["lawName"], "고용보험법")
        self.assertEqual(rows[0]["article"], "제58조")
        self.assertEqual(rows[0]["articleTitle"], "이직 사유에 따른 수급자격의 제한")
        self.assertEqual(rows[0]["lawId"], "001761")
        self.assertEqual(rows[0]["articleNo"], "58")
        self.assertEqual(rows[0]["effectiveDate"], "2026-09-18")
        self.assertEqual(rows[0]["mst"], "284449")
        self.assertTrue(rows[0]["excerpt"].startswith("제58조"))
        self.assertTrue(rows[0]["sourceUrl"].startswith("https://www.law.go.kr/"))

    def test_limit_truncates(self):
        rows = build_situation_rows("q", situation_payload(), 2, FETCHED_AT)
        self.assertEqual(len(rows), 2)

    def test_branch_article(self):
        rows = build_situation_rows("q", situation_payload(), 5, FETCHED_AT)
        self.assertEqual(rows[2]["article"], "제76조의3")
        self.assertEqual(rows[2]["articleBranch"], "3")

    def test_empty_results(self):
        self.assertEqual(build_situation_rows("q", {"결과": []}, 5, FETCHED_AT), [])

    def test_missing_key(self):
        self.assertEqual(build_situation_rows("q", {}, 5, FETCHED_AT), [])

    def test_missing_excerpt(self):
        payload = situation_payload()
        del payload["결과"][0]["발췌"]
        rows = build_situation_rows("q", payload, 5, FETCHED_AT)
        self.assertIsNone(rows[0]["excerpt"])


class TestBuildPrecedentRows(unittest.TestCase):
    def test_rows(self):
        rows = build_precedent_rows("부당해고", precedent_payload(), 5, FETCHED_AT)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["rank"], 1)
        self.assertEqual(rows[0]["precId"], "630277")
        self.assertEqual(rows[0]["caseNo"], "2025두32673")
        self.assertEqual(rows[0]["caseName"], "부당해고구제재심판정취소")
        self.assertEqual(rows[0]["decisionDate"], "2026-08-12")
        self.assertEqual(rows[0]["court"], "대법원")
        self.assertEqual(rows[0]["caseType"], "일반행정")
        self.assertEqual(rows[0]["decisionType"], "판결")
        self.assertEqual(rows[0]["precedentSource"], "대법원")
        self.assertTrue(rows[0]["bodyAvailable"])
        self.assertEqual(rows[0]["sourceUrl"], "https://www.law.go.kr/LSW/precInfoP.do?precSeq=630277")

    def test_body_unavailable(self):
        rows = build_precedent_rows("부당해고", precedent_payload(), 5, FETCHED_AT)
        second = rows[1]
        self.assertFalse(second["bodyAvailable"])
        self.assertIsNone(second["decisionType"])
        self.assertEqual(second["precedentSource"], "국세법령정보시스템")

    def test_limit(self):
        rows = build_precedent_rows("부당해고", precedent_payload(), 1, FETCHED_AT)
        self.assertEqual(len(rows), 1)

    def test_empty(self):
        self.assertEqual(build_precedent_rows("q", {"총건수": "0", "결과": []}, 5, FETCHED_AT), [])

    def test_apply_detail(self):
        rows = build_precedent_rows("부당해고", precedent_payload(), 5, FETCHED_AT)
        apply_precedent_detail(rows[0], precedent_detail_payload())
        row = rows[0]
        self.assertEqual(row["summary"], "[1] 근로계약 당사자 사이에 ...")
        self.assertIsNone(row["holdings"])
        self.assertEqual(row["referencedLaws"], "[1] 근로기준법 제23조")
        self.assertIn("2018두62492", row["referencedPrecedents"])
        self.assertEqual(row["text"], "【원고, 피상고인】 주식회사 ○○교통 ...")
        self.assertFalse(row["textTruncated"])

    def test_apply_detail_truncates(self):
        rows = build_precedent_rows("부당해고", precedent_payload(), 1, FETCHED_AT)
        detail = precedent_detail_payload()
        detail["판례내용"] = "가" * (core.PRECEDENT_TEXT_LIMIT + 100)
        apply_precedent_detail(rows[0], detail)
        self.assertEqual(len(rows[0]["text"]), core.PRECEDENT_TEXT_LIMIT)
        self.assertTrue(rows[0]["textTruncated"])

    def test_apply_detail_empty(self):
        rows = build_precedent_rows("부당해고", precedent_payload(), 1, FETCHED_AT)
        apply_precedent_detail(rows[0], {})
        self.assertIsNone(rows[0]["holdings"])
        self.assertIsNone(rows[0]["text"])
        self.assertIsNone(rows[0]["textTruncated"])


class TestMockRows(unittest.TestCase):
    def test_mock_law_row(self):
        row = mock_law_row("근로기준법", FETCHED_AT)
        self.assertEqual(row["rowType"], "law")
        self.assertTrue(row["mock"])
        self.assertEqual(row["dataSource"], DATA_SOURCE_MOCK)
        self.assertEqual(row["lawName"], "근로기준법")
        self.assertIsNone(row["sourceUrl"])

    def test_mock_upcoming(self):
        rows = mock_upcoming_change_rows("근로기준법", FETCHED_AT)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["changeType"], "개정")

    def test_mock_article(self):
        row = mock_article_row("근로기준법 제23조", {"lawName": "근로기준법", "articleNo": 23, "branch": ""}, FETCHED_AT)
        self.assertEqual(row["article"], "제23조")
        self.assertEqual(row["articleNo"], "23")
        self.assertIsNone(row["articleBranch"])
        self.assertTrue(row["text"].startswith("제23조"))

    def test_mock_article_branch(self):
        row = mock_article_row("근로기준법 제76조의3", {"lawName": "근로기준법", "articleNo": 76, "branch": "3"}, FETCHED_AT)
        self.assertEqual(row["article"], "제76조의3")
        self.assertEqual(row["articleBranch"], "3")

    def test_mock_situation(self):
        rows = mock_situation_rows("q", 5, FETCHED_AT)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["rank"], 1)

    def test_mock_situation_limit(self):
        self.assertEqual(len(mock_situation_rows("q", 1, FETCHED_AT)), 1)

    def test_mock_precedent(self):
        rows = mock_precedent_rows("부당해고", 5, False, FETCHED_AT)
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[0]["holdings"])
        rows2 = mock_precedent_rows("부당해고", 5, True, FETCHED_AT)
        self.assertIsNotNone(rows2[0]["holdings"])


class TestParseInput(unittest.TestCase):
    def test_live_requires_query(self):
        with self.assertRaises(InputError):
            parse_input({"mode": "live"})

    def test_mock_without_query_uses_defaults(self):
        options = parse_input({"mode": "mock"})
        self.assertEqual(options.law_names, ["근로기준법"])
        self.assertEqual(options.article_citations, ["근로기준법 제23조"])
        self.assertEqual(options.situation_queries, ["회사가 갑자기 그만두라고 해요"])
        self.assertEqual(options.precedent_queries, ["부당해고"])

    def test_defaults(self):
        options = parse_input({"lawNames": ["근로기준법"]})
        self.assertEqual(options.max_results_per_query, 5)
        self.assertEqual(options.request_delay_ms, 500)
        self.assertEqual(options.max_retries, 3)
        self.assertFalse(options.include_upcoming_changes)
        self.assertFalse(options.include_precedent_detail)
        self.assertEqual(options.precedent_search_in, "caseName")
        self.assertEqual(options.mode, "live")

    def test_dedupe_and_trim(self):
        options = parse_input({"lawNames": [" 근로기준법 ", "근로기준법", "", None, "민법"]})
        self.assertEqual(options.law_names, ["근로기준법", "민법"])

    def test_string_coerced_to_list(self):
        options = parse_input({"articleCitations": "근로기준법 제23조"})
        self.assertEqual(options.article_citations, ["근로기준법 제23조"])

    def test_wrong_type(self):
        with self.assertRaises(InputError):
            parse_input({"lawNames": {"a": 1}})

    def test_bad_mode(self):
        with self.assertRaises(InputError):
            parse_input({"mode": "beta", "lawNames": ["근로기준법"]})

    def test_bad_search_in(self):
        with self.assertRaises(InputError):
            parse_input({"precedentQueries": ["x"], "precedentSearchIn": "title"})

    def test_max_results_bounds(self):
        with self.assertRaises(InputError):
            parse_input({"lawNames": ["x"], "maxResultsPerQuery": 0})
        with self.assertRaises(InputError):
            parse_input({"lawNames": ["x"], "maxResultsPerQuery": 51})

    def test_not_object(self):
        with self.assertRaises(InputError):
            parse_input(["lawNames"])

    def test_date_range(self):
        options = parse_input({"precedentQueries": ["x"], "precedentDateFrom": "2020-01-01", "precedentDateTo": "2026-12-31"})
        self.assertEqual(options.precedent_date_from, "20200101")
        self.assertEqual(options.precedent_date_to, "20261231")

    def test_date_range_inverted(self):
        with self.assertRaises(InputError):
            parse_input({"precedentQueries": ["x"], "precedentDateFrom": "2026-01-01", "precedentDateTo": "2020-01-01"})

    def test_date_invalid(self):
        with self.assertRaises(InputError):
            parse_input({"precedentQueries": ["x"], "precedentDateFrom": "2026/01/01"})

    def test_bool_parsing(self):
        options = parse_input({"lawNames": ["x"], "includeUpcomingChanges": "true"})
        self.assertTrue(options.include_upcoming_changes)
        with self.assertRaises(InputError):
            parse_input({"lawNames": ["x"], "includeUpcomingChanges": "maybe"})

    def test_court_trimmed(self):
        options = parse_input({"precedentQueries": ["x"], "precedentCourt": "  대법원  "})
        self.assertEqual(options.precedent_court, "대법원")
        options2 = parse_input({"precedentQueries": ["x"], "precedentCourt": "   "})
        self.assertIsNone(options2.precedent_court)

    def test_caps_array_length(self):
        options = parse_input({"articleCitations": [f"법 제{i}조" for i in range(600)]})
        self.assertEqual(len(options.article_citations), core.MAX_ARTICLE_CITATIONS)

    def test_options_snapshot(self):
        options = parse_input({"lawNames": ["근로기준법"]})
        snap = options_snapshot(options)
        self.assertEqual(snap["lawNames"], 1)
        self.assertEqual(snap["mode"], "live")
        self.assertIn("requestDelayMs", snap)


class TestCollectResearch(unittest.TestCase):
    def test_law_card_and_article_flow(self):
        client = default_fake_client()
        options = parse_input({"lawNames": ["근로기준법"], "articleCitations": ["근로기준법 제23조"]})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        self.assertEqual([r["rowType"] for r in rows], ["law", "article"])
        self.assertEqual(stats["rowsByType"]["law"], 1)
        self.assertEqual(stats["rowsByType"]["article"], 1)
        self.assertEqual(stats["apiCalls"], 3)
        self.assertEqual(stats["errorCount"], 0)
        self.assertEqual(client.calls[0][0], "search_law_name")
        self.assertEqual(client.calls[1], ("get_law_info", {"mst": "286771"}))
        self.assertEqual(client.calls[2], ("get_article", {"law_name": "근로기준법", "no": 23}))

    def test_upcoming_changes_included(self):
        client = default_fake_client()
        options = parse_input({"lawNames": ["근로기준법"], "includeUpcomingChanges": True})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        types = [r["rowType"] for r in rows]
        self.assertEqual(types, ["law", "upcoming-change", "upcoming-change"])
        self.assertEqual(stats["rowsByType"]["upcoming-change"], 2)
        self.assertEqual(client.calls[2], ("get_upcoming_changes", {"law_name": "근로기준법"}))

    def test_no_law_match_records_error(self):
        client = FakeClient(responses={"search_law_name": {"query": "없는법", "총건수": "0", "결과": []}})
        options = parse_input({"lawNames": ["없는법"]})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        self.assertEqual(rows, [])
        self.assertEqual(stats["errorCount"], 1)
        self.assertEqual(stats["emptyQueries"], 1)
        self.assertEqual(stats["errors"][0]["type"], "law")

    def test_unparseable_citation(self):
        client = default_fake_client()
        options = parse_input({"articleCitations": ["근로기준법"]})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        self.assertEqual(rows, [])
        self.assertEqual(stats["errorCount"], 1)
        self.assertEqual(stats["apiCalls"], 0)

    def test_article_not_found(self):
        client = FakeClient(responses={"get_article": {"결과": "없음", "안내": "근로기준법 에 제9999조 이 없다."}})
        options = parse_input({"articleCitations": ["근로기준법 제9999조"]})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        self.assertEqual(rows, [])
        self.assertEqual(stats["errorCount"], 1)
        self.assertEqual(stats["emptyQueries"], 1)

    def test_mcp_error_is_recorded_and_continues(self):
        def failing_article(_args):
            raise McpToolError("찾지 못했다: '없는법률' 이라는 법령을 찾지 못했다.", code=-32001)

        client = default_fake_client()
        client.errors["get_article"] = (
            lambda args: McpToolError("찾지 못했다: '없는법률' 이라는 법령을 찾지 못했다.", code=-32001)
            if args.get("law_name") == "없는법률"
            else None
        )
        options = parse_input({"articleCitations": ["없는법률 제1조", "근로기준법 제23조"]})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        self.assertEqual(len(rows), 1)
        self.assertEqual(stats["errorCount"], 1)
        self.assertEqual(rows[0]["article"], "제23조")

    def test_situation_and_precedent(self):
        client = default_fake_client()
        options = parse_input({"situationQueries": ["회사가 갑자기 그만두라고 해요"], "precedentQueries": ["부당해고"], "maxResultsPerQuery": 2})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        self.assertEqual(stats["rowsByType"]["situation-result"], 2)
        self.assertEqual(stats["rowsByType"]["precedent"], 2)
        self.assertEqual(stats["apiCalls"], 2)
        search_args = client.calls[1][1]
        self.assertEqual(search_args, {"query": "부당해고", "display": 2})

    def test_precedent_options_passed(self):
        client = default_fake_client()
        options = parse_input(
            {
                "precedentQueries": ["부당해고"],
                "precedentSearchIn": "fullText",
                "precedentCourt": "대법원",
                "precedentDateFrom": "2020-01-01",
                "precedentDateTo": "2026-12-31",
            }
        )
        collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        args = client.calls[0][1]
        self.assertTrue(args["full_text"])
        self.assertEqual(args["court"], "대법원")
        self.assertEqual(args["date_from"], "20200101")
        self.assertEqual(args["date_to"], "20261231")

    def test_precedent_detail(self):
        client = default_fake_client()
        options = parse_input({"precedentQueries": ["부당해고"], "includePrecedentDetail": True})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        self.assertEqual(stats["rowsByType"]["precedent"], 2)
        self.assertEqual(client.calls[-1], ("get_precedent", {"prec_id": "630277"}))
        # Only the first precedent has full text available, so only one detail call.
        detail_calls = [c for c in client.calls if c[0] == "get_precedent"]
        self.assertEqual(len(detail_calls), 1)
        self.assertEqual(rows[0]["summary"], "[1] 근로계약 당사자 사이에 ...")

    def test_upcoming_error_does_not_drop_law_row(self):
        client = default_fake_client()
        client.errors["get_upcoming_changes"] = McpError("HTTP 500")
        options = parse_input({"lawNames": ["근로기준법"], "includeUpcomingChanges": True})
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        self.assertEqual([r["rowType"] for r in rows], ["law"])
        self.assertEqual(stats["errorCount"], 1)

    def test_mock_collect(self):
        options = parse_input({"mode": "mock"})
        rows, stats = collect_research(options, client=None, fetched_at=FETCHED_AT, mock=True)
        self.assertEqual(len(rows), 1 + 1 + 3 + 2)
        self.assertTrue(all(r["mock"] for r in rows))
        self.assertEqual(stats["apiCalls"], 0)
        self.assertEqual(stats["rowsByType"]["law"], 1)
        self.assertEqual(stats["rowsByType"]["article"], 1)
        self.assertEqual(stats["rowsByType"]["situation-result"], 3)
        self.assertEqual(stats["rowsByType"]["precedent"], 2)


class TestSummarize(unittest.TestCase):
    def test_summary_shape(self):
        options = parse_input({"lawNames": ["근로기준법"]})
        client = default_fake_client()
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        summary = summarize_rows(rows, stats=stats, mode="live", started_at=FETCHED_AT, finished_at=FETCHED_AT, options=options)
        self.assertEqual(summary["actor"], "korean-law-research")
        self.assertEqual(summary["mode"], "live")
        self.assertEqual(summary["stats"]["rowsPushed"], 1)
        self.assertEqual(summary["stats"]["rowsByType"]["law"], 1)
        self.assertEqual(summary["stats"]["rowsByType"]["article"], 0)
        self.assertIn("attribution", summary)
        self.assertEqual(summary["options"]["lawNames"], 1)

    def test_summary_counts_no_double(self):
        options = parse_input({"lawNames": ["근로기준법"], "articleCitations": ["근로기준법 제23조"]})
        client = default_fake_client()
        rows, stats = collect_research(options, client=client, fetched_at=FETCHED_AT, mock=False)
        summary = summarize_rows(rows, stats=stats, mode="live", started_at=FETCHED_AT, finished_at=FETCHED_AT, options=options)
        self.assertEqual(summary["stats"]["rowsByType"]["law"], 1)
        self.assertEqual(summary["stats"]["rowsByType"]["article"], 1)
        self.assertEqual(sum(summary["stats"]["rowsByType"].values()), 2)


class TestLawMcpClient(unittest.TestCase):
    def test_call_tool_parses_json_text(self):
        client = LawMcpClient(delay_ms=0)
        captured = {}

        def fake_post(body):
            captured["body"] = json.loads(body.decode("utf-8"))
            inner = json.dumps({"query": "민법", "총건수": "1", "결과": []}, ensure_ascii=False)
            return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": inner}]}}).encode("utf-8")

        client._post_once = fake_post  # type: ignore[method-assign]
        data = client.call_tool("search_law_name", {"query": "민법"})
        self.assertEqual(data["query"], "민법")
        self.assertEqual(captured["body"]["method"], "tools/call")
        self.assertEqual(captured["body"]["params"]["name"], "search_law_name")
        self.assertEqual(client.api_calls, 1)
        self.assertEqual(client.http_attempts, 1)

    def test_call_tool_raises_on_jsonrpc_error(self):
        client = LawMcpClient(delay_ms=0)
        client._post_once = lambda body: json.dumps(  # type: ignore[method-assign]
            {"jsonrpc": "2.0", "id": 1, "error": {"code": -32001, "message": "찾지 못했다"}}
        ).encode("utf-8")
        with self.assertRaises(McpToolError) as ctx:
            client.call_tool("get_article", {"law_name": "없는법률", "no": 1})
        self.assertEqual(ctx.exception.code, -32001)

    def test_retries_on_429_then_succeeds(self):
        sleeps = []
        client = LawMcpClient(max_retries=3, delay_ms=0, sleep=sleeps.append)
        state = {"n": 0}

        def fake_post(body):
            state["n"] += 1
            if state["n"] == 1:
                raise urllib.error.HTTPError("u", 429, "Too Many Requests", {"Retry-After": "1"}, None)
            inner = json.dumps({"ok": True})
            return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": inner}]}}).encode("utf-8")

        client._post_once = fake_post  # type: ignore[method-assign]
        data = client.call_tool("search_law_name", {"query": "x"})
        self.assertTrue(data["ok"])
        self.assertEqual(client.http_attempts, 2)
        self.assertTrue(any(abs(s - 1.0) < 0.001 for s in sleeps))

    def test_no_retry_on_400(self):
        client = LawMcpClient(max_retries=3, delay_ms=0, sleep=lambda s: None)

        def fake_post(body):
            raise urllib.error.HTTPError("u", 400, "Bad Request", {}, None)

        client._post_once = fake_post  # type: ignore[method-assign]
        with self.assertRaises(McpError):
            client.call_tool("search_law_name", {"query": "x"})
        self.assertEqual(client.http_attempts, 1)

    def test_retry_exhausted_raises(self):
        client = LawMcpClient(max_retries=1, delay_ms=0, sleep=lambda s: None)

        def fake_post(body):
            raise urllib.error.URLError("down")

        client._post_once = fake_post  # type: ignore[method-assign]
        with self.assertRaises(McpError):
            client.call_tool("search_law_name", {"query": "x"})
        self.assertEqual(client.http_attempts, 2)

    def test_empty_content_raises(self):
        client = LawMcpClient(delay_ms=0)
        client._post_once = lambda body: json.dumps(  # type: ignore[method-assign]
            {"jsonrpc": "2.0", "id": 1, "result": {"content": []}}
        ).encode("utf-8")
        with self.assertRaises(McpError):
            client.call_tool("search_law_name", {"query": "x"})

    def test_delay_between_requests(self):
        sleeps = []
        client = LawMcpClient(delay_ms=500, sleep=sleeps.append)

        def fake_post(body):
            inner = json.dumps({"ok": True})
            return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": inner}]}}).encode("utf-8")

        client._post_once = fake_post  # type: ignore[method-assign]
        client.call_tool("a", {})
        self.assertEqual(sleeps, [])
        client.call_tool("b", {})
        self.assertEqual(sleeps, [0.5])

    def test_plain_text_content_returned(self):
        client = LawMcpClient(delay_ms=0)
        client._post_once = lambda body: json.dumps(  # type: ignore[method-assign]
            {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "plain notice"}]}}
        ).encode("utf-8")
        self.assertEqual(client.call_tool("x", {}), {"text": "plain notice"})


class TestMisc(unittest.TestCase):
    def test_utc_now_iso(self):
        value = utc_now_iso()
        self.assertTrue(value.endswith("Z"))
        self.assertIn("T", value)

    def test_clean_str(self):
        self.assertIsNone(core._clean_str(""))
        self.assertIsNone(core._clean_str("확인 불가"))
        self.assertEqual(core._clean_str(" 값 "), "값")

    def test_to_int(self):
        self.assertEqual(core._to_int("23"), 23)
        self.assertEqual(core._to_int(1), 1)
        self.assertIsNone(core._to_int("x"))
        self.assertIsNone(core._to_int(None))

    def test_format_article_label(self):
        self.assertEqual(core._format_article_label(23, ""), "제23조")
        self.assertEqual(core._format_article_label(76, "3"), "제76조의3")
        self.assertIsNone(core._format_article_label(None, ""))

    def test_split_article_label(self):
        article, title = core._split_article_label("제43조의6(체불사업주 명단공개 등을 위한 자료제공 등의 요청)")
        self.assertEqual(article, "제43조의6")
        self.assertEqual(title, "체불사업주 명단공개 등을 위한 자료제공 등의 요청")
        article2, title2 = core._split_article_label("제10조")
        self.assertEqual(article2, "제10조")
        self.assertIsNone(title2)

    def test_change_text_delete(self):
        text = core._build_change_text({"구분": "삭제", "구분2": None}, [{"type": "삭제", "location": "제5조", "old": "옛 조문", "new": None}])
        self.assertIn("삭제", text)


if __name__ == "__main__":
    unittest.main()
