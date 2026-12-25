"""Pipeline tests for src/main.py process() (no SDK, no network)."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from src.core import InputError  # noqa: E402
from src.main import process  # noqa: E402
from test_core import FakeClient, default_fake_client  # noqa: E402


def run(coro):
    return asyncio.run(coro)


class PipelineCase(unittest.TestCase):
    def setUp(self):
        self.pushed = []
        self.summary = None

        async def push_rows(batch):
            self.pushed.extend(list(batch))

        async def set_summary(summary):
            self.summary = summary

        self.push_rows = push_rows
        self.set_summary = set_summary

    def make_charge(self, limit_after=None):
        calls = []

        async def charge_row(row):
            calls.append(row)
            if limit_after is not None and len(calls) > limit_after:
                return False
            return True

        return charge_row, calls

    def run_process(self, input_data, **kwargs):
        return run(
            process(
                input_data,
                push_rows=self.push_rows,
                set_summary=self.set_summary,
                **kwargs,
            )
        )


class TestMockPipeline(PipelineCase):
    def test_default_mock_run(self):
        summary = self.run_process({"mode": "mock"})
        # 1 law + 1 article + 3 situation-results + 2 precedents
        self.assertEqual(len(self.pushed), 7)
        self.assertEqual(summary["stats"]["rowsPushed"], 7)
        self.assertEqual(summary["stats"]["rowsByType"]["law"], 1)
        self.assertEqual(summary["stats"]["rowsByType"]["article"], 1)
        self.assertEqual(summary["stats"]["rowsByType"]["situation-result"], 3)
        self.assertEqual(summary["stats"]["rowsByType"]["precedent"], 2)
        self.assertEqual(summary["stats"]["apiCalls"], 0)
        self.assertFalse(summary["billing"]["enabled"])
        self.assertEqual(summary["billing"]["billedEvents"], 0)
        self.assertEqual(summary["billing"]["pushedRows"], 7)
        self.assertTrue(all(row["mock"] and row["dataSource"] == "mock" for row in self.pushed))
        self.assertEqual(self.summary, summary)
        self.assertEqual(self.summary["mode"], "mock")

    def test_mock_with_queries(self):
        summary = self.run_process(
            {
                "mode": "mock",
                "lawNames": ["민법", "주차장법"],
                "articleCitations": ["민법 제750조"],
                "situationQueries": ["임금 체불"],
                "precedentQueries": ["손해배상"],
                "maxResultsPerQuery": 1,
                "includeUpcomingChanges": True,
                "includePrecedentDetail": True,
            }
        )
        rows = self.pushed
        # 2 laws + 2 upcoming-change rows + 1 article + 1 situation + 1 precedent
        self.assertEqual(len(rows), 7)
        self.assertEqual(summary["stats"]["rowsByType"]["upcoming-change"], 2)
        self.assertEqual(summary["stats"]["rowsByType"]["situation-result"], 1)
        precedent_rows = [r for r in rows if r["rowType"] == "precedent"]
        self.assertEqual(len(precedent_rows), 1)
        self.assertIsNotNone(precedent_rows[0]["holdings"])

    def test_mock_never_charges_even_when_configured(self):
        charge_row, calls = self.make_charge()
        summary = self.run_process(
            {"mode": "mock"},
            charge_row=charge_row,
            charging_configured=True,
        )
        self.assertEqual(calls, [])
        self.assertFalse(summary["billing"]["enabled"])
        self.assertEqual(summary["billing"]["billedEvents"], 0)


class TestLivePipeline(PipelineCase):
    def test_live_run_charges_every_row(self):
        charge_row, calls = self.make_charge()
        summary = self.run_process(
            {
                "mode": "live",
                "lawNames": ["근로기준법"],
                "articleCitations": ["근로기준법 제23조"],
                "situationQueries": ["회사가 갑자기 그만두라고 해요"],
                "precedentQueries": ["부당해고"],
                "maxResultsPerQuery": 2,
            },
            charge_row=charge_row,
            charging_configured=True,
            client=default_fake_client(),
        )
        # law 1 + article 1 + situation 2 + precedent 2 = 6
        self.assertEqual(len(self.pushed), 6)
        self.assertEqual(len(calls), 6)
        self.assertEqual(summary["billing"]["billedEvents"], 6)
        self.assertEqual(summary["billing"]["pushedRows"], 6)
        self.assertTrue(summary["billing"]["enabled"])
        self.assertFalse(summary["billing"]["limitReached"])
        self.assertEqual(summary["billing"]["eventName"], "result-row")
        self.assertEqual(summary["stats"]["apiCalls"], 5)

    def test_charge_limit_stops_rows(self):
        charge_row, calls = self.make_charge(limit_after=2)
        summary = self.run_process(
            {"mode": "live", "lawNames": ["근로기준법"], "articleCitations": ["근로기준법 제23조"], "situationQueries": ["q"]},
            charge_row=charge_row,
            charging_configured=True,
            client=default_fake_client(),
        )
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(self.pushed), 2)
        self.assertTrue(summary["billing"]["limitReached"])
        self.assertEqual(summary["billing"]["billedEvents"], 2)
        self.assertEqual(summary["billing"]["pushedRows"], 2)

    def test_live_without_charging_config(self):
        charge_row, calls = self.make_charge()
        summary = self.run_process(
            {"mode": "live", "lawNames": ["근로기준법"]},
            charge_row=charge_row,
            charging_configured=False,
            client=default_fake_client(),
        )
        self.assertEqual(calls, [])
        self.assertEqual(len(self.pushed), 1)
        self.assertFalse(summary["billing"]["enabled"])

    def test_live_env_flag_enables_charge(self):
        charge_row, calls = self.make_charge()
        summary = self.run_process(
            {"mode": "live", "lawNames": ["근로기준법"]},
            charge_row=charge_row,
            env={"ACTOR_TEST_PAY_PER_EVENT": "1"},
            client=default_fake_client(),
        )
        self.assertEqual(len(calls), 1)
        self.assertTrue(summary["billing"]["enabled"])

    def test_live_with_errors_only_pushes_nothing(self):
        client = FakeClient(responses={"search_law_name": {"query": "없는법", "총건수": "0", "결과": []}})
        charge_row, calls = self.make_charge()
        summary = self.run_process(
            {"mode": "live", "lawNames": ["없는법"]},
            charge_row=charge_row,
            charging_configured=True,
            client=client,
        )
        self.assertEqual(self.pushed, [])
        self.assertEqual(calls, [])
        self.assertEqual(summary["stats"]["errorCount"], 1)
        self.assertEqual(summary["stats"]["rowsPushed"], 0)

    def test_input_error_propagates(self):
        with self.assertRaises(InputError):
            self.run_process({"mode": "live"})

    def test_precedent_detail_included(self):
        summary = self.run_process(
            {"mode": "live", "precedentQueries": ["부당해고"], "includePrecedentDetail": True, "maxResultsPerQuery": 2},
            charge_row=None,
            charging_configured=False,
            client=default_fake_client(),
        )
        self.assertEqual(len(self.pushed), 2)
        self.assertEqual(self.pushed[0]["summary"], "[1] 근로계약 당사자 사이에 ...")
        self.assertEqual(self.pushed[0]["holdings"], None)
        self.assertEqual(summary["stats"]["apiCalls"], 2)

    def test_upcoming_changes_rows_pushed(self):
        summary = self.run_process(
            {"mode": "live", "lawNames": ["근로기준법"], "includeUpcomingChanges": True},
            charge_row=None,
            charging_configured=False,
            client=default_fake_client(),
        )
        self.assertEqual([r["rowType"] for r in self.pushed], ["law", "upcoming-change", "upcoming-change"])
        self.assertEqual(summary["stats"]["rowsByType"]["upcoming-change"], 2)


if __name__ == "__main__":
    unittest.main()
