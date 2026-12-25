"""Apify Actor entry point for the Korean Law Research Actor.

Run locally (with the Apify SDK installed and a local storage directory):
    APIFY_LOCAL_STORAGE_DIR=./storage python -m src.main
Run the unit tests:
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Awaitable, Callable, Sequence

from apify import Actor

from .core import (
    DATA_SOURCE_LIVE,
    DATA_SOURCE_MOCK,
    InputError,
    LawMcpClient,
    Options,
    collect_research,
    parse_input,
    summarize_rows,
    utc_now_iso,
)

PushRowsFn = Callable[[Sequence[dict[str, Any]]], Awaitable[None]]
SetSummaryFn = Callable[[dict[str, Any]], Awaitable[None]]
ChargeFn = Callable[[dict[str, Any]], Awaitable[bool]]
LogFn = Callable[[str], None]

PUSH_CHUNK_SIZE = 500
EVENT_NAME = "result-row"


def _log_noop(message: str) -> None:  # pragma: no cover - default logger for tests
    return None


async def process(
    input_data: dict[str, Any],
    *,
    push_rows: PushRowsFn,
    set_summary: SetSummaryFn,
    charge_row: ChargeFn | None = None,
    log: LogFn | None = None,
    client: Any | None = None,
    env: dict[str, str] | None = None,
    charging_configured: bool | None = None,
) -> dict[str, Any]:
    """Run the full pipeline for one Actor run and return the summary.

    Apify-specific pieces are injected as callbacks so the pipeline can be
    tested without the SDK or the network.
    """
    log = log or _log_noop
    env = env if env is not None else dict(os.environ)
    started_at = utc_now_iso()

    options: Options = parse_input(input_data, env=env)
    mode = options.mode
    fetched_at = utc_now_iso()

    log(
        f"Starting Korean Law Research in {mode!r} mode: lawNames={len(options.law_names)}, "
        f"articleCitations={len(options.article_citations)}, "
        f"situationQueries={len(options.situation_queries)}, "
        f"precedentQueries={len(options.precedent_queries)}, "
        f"maxResultsPerQuery={options.max_results_per_query}, "
        f"includeUpcomingChanges={options.include_upcoming_changes}, "
        f"includePrecedentDetail={options.include_precedent_detail}."
    )

    if mode == "mock":
        rows, stats = collect_research(
            options, client=None, fetched_at=fetched_at, mock=True, log=log
        )
    else:
        if client is None:
            client = LawMcpClient(
                max_retries=options.max_retries, delay_ms=options.request_delay_ms
            )
        rows, stats = collect_research(
            options, client=client, fetched_at=fetched_at, mock=False, log=log
        )

    # Pay-per-event billing: one event per result row pushed in live mode.
    billing: dict[str, Any] = {
        "enabled": False,
        "eventName": EVENT_NAME,
        "billedEvents": 0,
        "limitReached": False,
        "pushedRows": 0,
    }
    if charging_configured is None:
        charging_configured = _charging_configured(env)
    should_charge = mode == "live" and charge_row is not None and charging_configured
    push_list: list[dict[str, Any]] = list(rows)
    if should_charge and charge_row is not None:
        billing["enabled"] = True
        charged: list[dict[str, Any]] = []
        for row in rows:
            keep_going = await charge_row(row)
            if keep_going is False:
                billing["limitReached"] = True
                log("Pay-per-event charge limit reached; stopping further rows.")
                break
            charged.append(row)
            billing["billedEvents"] += 1
        push_list = charged
    elif mode == "live" and charge_row is not None:
        log("Pay-per-event pricing is not configured for this Actor; skipping charge calls.")

    for start in range(0, len(push_list), PUSH_CHUNK_SIZE):
        await push_rows(push_list[start:start + PUSH_CHUNK_SIZE])
    billing["pushedRows"] = len(push_list)

    finished_at = utc_now_iso()
    summary = summarize_rows(
        push_list,
        stats=stats,
        mode=mode,
        started_at=started_at,
        finished_at=finished_at,
        options=options,
    )
    summary["billing"] = billing
    await set_summary(summary)

    log(
        "Finished: "
        f"{summary['stats']['rowsPushed']} row(s) pushed "
        f"(law {summary['stats']['rowsByType'].get('law', 0)}, "
        f"article {summary['stats']['rowsByType'].get('article', 0)}, "
        f"situation-result {summary['stats']['rowsByType'].get('situation-result', 0)}, "
        f"precedent {summary['stats']['rowsByType'].get('precedent', 0)}, "
        f"upcoming-change {summary['stats']['rowsByType'].get('upcoming-change', 0)}), "
        f"MCP calls {summary['stats']['apiCalls']}, errors {summary['stats']['errorCount']}."
    )
    return summary


def _charging_configured(env: dict[str, str]) -> bool:
    """Fallback check for local runs / tests (env-var based)."""
    test_flag = str(env.get("ACTOR_TEST_PAY_PER_EVENT", "")).strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    if test_flag:
        return True
    pricing = env.get("APIFY_ACTOR_PRICING_INFO")
    if not pricing:
        return False
    stripped = pricing.strip()
    return stripped not in ("", "{}", "null")


def _actor_charging_configured() -> bool:
    """Ask the Apify SDK whether this run has pay-per-event pricing for our event."""
    try:
        pricing = Actor.get_charging_manager().get_pricing_info()
    except Exception:  # pragma: no cover - defensive
        return False
    if pricing is None:
        return False
    is_ppe = getattr(pricing, "is_pay_per_event", False) or (
        getattr(pricing, "pricing_model", None) == "PAY_PER_EVENT"
    )
    if not is_ppe:
        return False
    # Apify SDK 4.x exposes per_event_prices; the older 3.x shape is kept as a fallback.
    prices = getattr(pricing, "per_event_prices", None)
    if isinstance(prices, dict):
        return EVENT_NAME in prices
    pricing_per_event = getattr(pricing, "pricing_per_event", None)
    events = getattr(pricing_per_event, "actor_charge_events", None) or {}
    return EVENT_NAME in events


def _total_queries(stats: dict[str, Any]) -> int:
    queries = stats.get("queries") or {}
    return sum(int(v or 0) for v in queries.values())


async def main() -> None:
    async with Actor:
        actor_input = await Actor.get_input() or {}
        if not isinstance(actor_input, dict):
            await Actor.fail(status_message="Actor input must be a JSON object.")
            return

        async def push_rows(batch: Sequence[dict[str, Any]]) -> None:
            await Actor.push_data(list(batch))

        async def set_summary(summary: dict[str, Any]) -> None:
            await Actor.set_value("SUMMARY", summary)

        async def charge_row(_row: dict[str, Any]) -> bool:
            result = await Actor.charge(event_name=EVENT_NAME)
            return not getattr(result, "event_charge_limit_reached", False)

        try:
            summary = await process(
                actor_input,
                push_rows=push_rows,
                set_summary=set_summary,
                charge_row=charge_row,
                log=Actor.log.info,
                charging_configured=_actor_charging_configured(),
            )
            stats = summary.get("stats", {})
            total_queries = _total_queries(stats)
            if stats.get("rowsPushed", 0) == 0 and stats.get("errorCount", 0) > 0:
                if stats.get("errorCount", 0) >= total_queries:
                    errors = stats.get("errors", [])[:3]
                    detail = "; ".join(f"{e.get('query')}: {e.get('error')}" for e in errors)
                    message = (
                        "No query could be answered. Check your queries and network access. "
                        f"First errors: {detail}"
                    )
                    Actor.log.error("%s", message)
                    await Actor.fail(status_message=message)
                    return
                Actor.log.warning(
                    "%s of %s quer(ies) failed; see SUMMARY stats.errors for details.",
                    stats.get("errorCount"),
                    total_queries,
                )
            if stats.get("rowsPushed", 0) == 0:
                Actor.log.warning(
                    "No row matched the queries. Check spelling / citation format "
                    "('<law name> 제N조') or set mode to 'mock' to try the Actor without network calls."
                )
        except InputError as error:
            Actor.log.error("Input error: %s", error)
            await Actor.fail(status_message=str(error))
        except Exception as error:  # pragma: no cover - last-resort guard
            Actor.log.exception("Unexpected error while running the Actor.")
            await Actor.fail(status_message=f"Unexpected error: {error!r}")


if __name__ == "__main__":
    asyncio.run(main())
