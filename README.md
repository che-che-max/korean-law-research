# Korean Law Research — Statutes, Articles & Precedents (대한민국 법령·판례 조사)

Research **Korean statutes, article text, court precedents and upcoming amendments** from the official **Ministry of Government Legislation (법제처) National Law Information Center OPEN LAW MCP** (`https://www.law.go.kr/lawmcp`) — **no login and no API key required**.

Give the Actor law names, article citations (such as `근로기준법 제23조`), plain-Korean situation descriptions or precedent search terms, and it returns **flat, normalized English-field rows** with ISO dates and a law.go.kr source link on every row — ready for CSV, Excel, JSON, RAG pipelines or AI agents.

A free **mock / dry-run mode** returns deterministic synthetic sample rows without any network call.

> This is an independent tool and is **not affiliated with, endorsed by, or sponsored by the Ministry of Government Legislation (법제처), law.go.kr or Apify**.
> **This is not legal advice.** Law data has no binding legal effect — see [Data source, attribution and terms](#data-source-attribution-and-terms).

---

## What it returns (5 row types)

Every dataset row carries `rowType` and the common columns (`query`, `lawName`, `effectiveDate`, `article`, `articleTitle`, `text`, `sourceUrl`, `dataSource`, `mock`, `fetchedAt`, ...). Fields that do not apply to a row type are `null`.

| rowType | Triggered by | What one row is | Key fields |
|---|---|---|---|
| `law` | `lawNames` (1 row per law) | Law card from `search_law_name` + `get_law_info` | `lawId`, `lawType`, `ministry`, `ministryPhone`, `departments[]`, `effectiveDate`, `promulgationDate`, `promulgationNumber`, `amendmentType`, `mst`, `upcomingChanges[]`, `latestAmendmentReason`, `matchedBy` (`exact`/`alias`/`partial`) |
| `article` | `articleCitations` (1 row per citation) | Full article text from `get_article` | `article` (`제23조`, `제76조의3`), `articleNo`, `articleBranch`, `articleTitle`, `paragraphs[]` (항), `text` (본문 + 항), `effectiveDate` |
| `situation-result` | `situationQueries` (up to `maxResultsPerQuery`) | Provision matched by the official semantic search (`search_situation`) | `rank`, `lawName`, `lawId`, `article`, `articleTitle`, `excerpt`, `mst`, `effectiveDate` |
| `precedent` | `precedentQueries` (up to `maxResultsPerQuery`) | Court precedent search hit (`search_precedent`) | `rank`, `precId`, `caseNo`, `caseName`, `court`, `decisionDate`, `caseType`, `decisionType`, `precedentSource`, `bodyAvailable` |
| `precedent` (enriched) | `includePrecedentDetail: true` | Same row plus `get_precedent` detail | `summary` (판시사항), `holdings` (판결요지), `referencedLaws`, `referencedPrecedents`, `text` (판례내용, max 5,000 chars), `textTruncated` |
| `upcoming-change` | `includeUpcomingChanges: true` + `lawNames` | Article changed by the **earliest scheduled** (not yet in force) amendment, from `get_upcoming_changes` | `changeType` (신설/개정/삭제), `article`, `articleTitle`, `changes[]` (위치, 구 → 신), `text`, `changeCounts`, `comparisonMethod` |

Full field definitions are in `.actor/dataset_schema.json` and visible in Apify Console as the **Overview / Laws / Articles / Precedents / Upcoming changes / All fields** dataset views.

---

## Quick start

**First time here?** Run with `"mode": "mock"` to see the row shapes (`law`, `article`, `situation-result`, `precedent`, `upcoming-change`) without any network call. Then switch `"mode"` to `"live"` — no API key or login is needed, and every row carries its law.go.kr `sourceUrl`.

### 1) Try it with no network call (mock / dry-run)

```json
{
  "lawNames": ["근로기준법", "정보통신망법"],
  "articleCitations": ["근로기준법 제23조", "근로기준법 제76조의3"],
  "situationQueries": ["회사가 갑자기 그만두라고 해요"],
  "precedentQueries": ["부당해고"],
  "maxResultsPerQuery": 3,
  "includeUpcomingChanges": true,
  "mode": "mock"
}
```

Mock mode returns deterministic synthetic rows for the queries you enter (or built-in sample queries when every field is empty), marked `mock: true` and `dataSource: "mock"` with `sourceUrl: null`. **Mock runs never charge the per-row `result-row` event** — only Apify's synthetic `apify-actor-start` event ($0.00005 per run start) applies. Mock runs validate the same input rules as live runs.

### 2) Live run — one of everything

```json
{
  "lawNames": ["근로기준법", "정보통신망법"],
  "articleCitations": ["근로기준법 제23조", "근로기준법 제76조의3"],
  "situationQueries": ["회사가 갑자기 그만두라고 해요"],
  "precedentQueries": ["부당해고"],
  "maxResultsPerQuery": 3,
  "includeUpcomingChanges": true,
  "includePrecedentDetail": true,
  "requestDelayMs": 400,
  "mode": "live"
}
```

### 3) Live run — compliance watch (law cards + upcoming amendments)

```json
{
  "lawNames": ["근로기준법", "개인정보 보호법", "주차장법"],
  "includeUpcomingChanges": true,
  "mode": "live"
}
```

### 4) Live run — precedent research

```json
{
  "precedentQueries": ["부당해고", "손해배상(기)"],
  "precedentSearchIn": "fullText",
  "precedentCourt": "대법원",
  "precedentDateFrom": "2020-01-01",
  "precedentDateTo": "2026-12-31",
  "maxResultsPerQuery": 10,
  "includePrecedentDetail": true,
  "mode": "live"
}
```

Fill **at least one** of `lawNames`, `articleCitations`, `situationQueries`, `precedentQueries` in live mode — otherwise the run fails at input validation (so you are not charged for a run without queries).

---

## Input reference

| Field | Type | Default | Description |
|---|---|---|---|
| `lawNames` | string[] (max 200) | – | Law names, partial names or official abbreviations (e.g. `근로기준법`, `정보통신망법`). Each name → 1 `law` row: exact name match first, then official abbreviation (`약칭`), otherwise the first search hit (`matchedBy: partial`). Always exactly 1 row per name (`maxResultsPerQuery` does not apply). |
| `articleCitations` | string[] (max 500) | – | Citations `'<law name> 제N조'` or `'<law name> 제N조의M'` (e.g. `근로기준법 제23조`, `근로기준법 제76조의3`, `민법 제750조`). Each citation → 1 `article` row. A trailing `제N항`, `①` or `(제목)` is allowed; unparseable citations are skipped and logged in `SUMMARY` → `stats.errors` (no row, no charge). |
| `situationQueries` | string[] (max 100) | – | Plain-Korean situation descriptions (e.g. `회사가 갑자기 그만두라고 해요`). Up to `maxResultsPerQuery` `situation-result` rows per query, ranked by the official semantic search. |
| `precedentQueries` | string[] (max 100) | – | Court precedent search terms. Up to `maxResultsPerQuery` `precedent` rows per query (search scope: `precedentSearchIn`). |
| `maxResultsPerQuery` | integer 1–50 | `5` | Top results kept per `situationQueries` and `precedentQueries` item. Does **not** apply to `lawNames` or `articleCitations`. The main lever for controlling pay-per-event cost. |
| `includeUpcomingChanges` | boolean | `false` | For each law in `lawNames`, also fetch the **earliest** scheduled (not yet in force) amendment and emit `upcoming-change` rows (one per changed article). No row is emitted for a law without a scheduled amendment. Applies only to `lawNames`. |
| `includePrecedentDetail` | boolean | `false` | For each `precedent` row whose full text is available (`bodyAvailable: true`), call `get_precedent` and add `summary`, `holdings`, `referencedLaws`, `referencedPrecedents`, `text` (max 5,000 chars, `textTruncated`). Adds one MCP call and a much larger row per precedent. Applies only to `precedentQueries`. |
| `precedentSearchIn` | `caseName` \| `fullText` | `caseName` | `fullText` searches the body of judgments — broader, but the top rows may be less precise. |
| `precedentCourt` | string | – | Keep only precedents from this court (official name, e.g. `대법원`, `서울고등법원`). |
| `precedentDateFrom` / `precedentDateTo` | date (YYYY-MM-DD) | – | Keep precedents decided within this date range (inclusive). `From` must be on or before `To`. |
| `mode` | `live` \| `mock` | `live` | `mock` never touches the network and never charges the `result-row` event. |
| `requestDelayMs` | integer 0–5000 | `500` | Pause between consecutive law.go.kr requests. The Ministry asks users not to make excessive calls in a short period — keep this at 300 ms or more. |
| `maxRetries` | integer 0–6 | `3` | Retries on HTTP 429 / 5xx / network errors with exponential backoff + jitter (429 honors `Retry-After`). 4xx and JSON-RPC tool errors are not retried. |

---

## Output row reference (46 fields)

| Field | Type | Notes |
|---|---|---|
| `rowType` | string | `law` \| `article` \| `situation-result` \| `precedent` \| `upcoming-change` |
| `query` | string | The input query this row answers |
| `matchedBy` | string \| null | law rows: `exact` \| `alias` \| `partial` |
| `lawName`, `lawId`, `lawType`, `ministry`, `ministryPhone` | string \| null | 법령명, 법령ID, 법종구분, 소관부처, 전화번호 |
| `departments` | array \| null | law rows: `[{name, phone}]` (담당부서) |
| `effectiveDate`, `promulgationDate` | string \| null | ISO `YYYY-MM-DD` (시행일자, 공포일자) |
| `promulgationNumber`, `amendmentType` | string \| null | 공포번호, 제개정구분 |
| `mst` | string \| null | 법령일련번호 of the version referred to (`null` for article rows — `get_article` does not return one) |
| `upcomingChanges` | array \| null | law rows: scheduled versions `[{effectiveDate, promulgationDate, promulgationNumber, amendmentType, mst, splitEffectiveDates[]}]`; `[]` when none |
| `latestAmendmentReason` | string \| null | law rows: 제개정이유 내용 from `get_law_info` (may describe a version that is not yet in force — check `effectiveDate`) |
| `article`, `articleNo`, `articleBranch`, `articleTitle` | string \| null | e.g. `제76조의3`, `76`, `3`, `직장 내 괴롭힘 발생 시 조치` |
| `text` | string \| null | article: 본문 + all 항; precedent detail: 판례내용 (max 5,000 chars); upcoming-change: before → after text |
| `paragraphs` | array \| null | article rows: `[{no, text}]` (항) |
| `excerpt` | string \| null | situation-result: 발췌 |
| `rank` | integer \| null | 1-based position within the query's results |
| `precId`, `caseNo`, `caseName`, `court`, `decisionDate`, `caseType`, `decisionType`, `precedentSource` | string \| null | precedent fields |
| `bodyAvailable` | boolean \| null | precedent: `false` when law.go.kr reports 본문조회 불가 |
| `holdings`, `summary`, `referencedLaws`, `referencedPrecedents` | string \| null | precedent detail only (판결요지, 판시사항, 참조조문, 참조판례) |
| `textTruncated` | boolean \| null | precedent detail: `true` when `text` was cut at 5,000 chars |
| `changeType` | string \| null | upcoming-change: 신설 \| 개정 \| 삭제 |
| `changeCounts` | object \| null | upcoming-change: `{new, amended, deleted}` (대비.요약) |
| `comparisonMethod` | string \| null | upcoming-change: 대비.방식 |
| `changes` | array \| null | upcoming-change: `[{type, location, old, new}]` |
| `sourceUrl` | string \| null | law.go.kr page for the law / article / precedent (`null` in mock rows) |
| `dataSource` | string | `law.go.kr-mcp` (live) or `mock` |
| `mock` | boolean | `true` for synthetic mock rows |
| `fetchedAt` | string | UTC timestamp (ISO 8601) |

### Real sample rows (live run, 2026-12-25)

`article` row for `근로기준법 제23조`:

```json
{
  "rowType": "article",
  "query": "근로기준법 제23조",
  "lawName": "근로기준법",
  "article": "제23조",
  "articleNo": "23",
  "articleBranch": null,
  "articleTitle": "해고 등의 제한",
  "effectiveDate": "2026-12-10",
  "text": "제23조(해고 등의 제한)\n① 사용자는 근로자에게 정당한 이유 없이 해고, 휴직, 정직, 전직, 감봉, 그 밖의 징벌(懲罰)(이하 \"부당해고등\"이라 한다)을 하지 못한다.\n② 사용자는 근로자가 업무상 부상 또는 질병의 요양을 위하여 휴업한 기간과 그 후 30일 동안 또는 산전(産前)ㆍ산후(産後)의 여성이 이 법에 따라 휴업한 기간과 그 후 30일 동안은 해고하지 못한다. 다만, 사용자가 제84조에 따라 일시보상을 하였을 경우 또는 사업을 계속할 수 없게 된 경우에는 그러하지 아니하다.",
  "sourceUrl": "https://www.law.go.kr/법령/근로기준법/제23조",
  "dataSource": "law.go.kr-mcp",
  "mock": false
}
```

`upcoming-change` row for `근로기준법` (earliest scheduled version, effective 2027-01-01):

```json
{
  "rowType": "upcoming-change",
  "lawName": "근로기준법",
  "effectiveDate": "2027-01-01",
  "promulgationDate": "2026-04-07",
  "promulgationNumber": "21533",
  "amendmentType": "일부개정",
  "changeType": "개정",
  "article": "제43조의6",
  "articleTitle": "체불사업주 명단공개 등을 위한 자료제공 등의 요청",
  "changeCounts": {"new": 1, "amended": 2, "deleted": 0},
  "comparisonMethod": "조 단위 대조(분리시행)",
  "sourceUrl": "https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=285279&efYd=20270101"
}
```

`precedent` row for `부당해고` (with `includePrecedentDetail: true`):

```json
{
  "rowType": "precedent",
  "query": "부당해고",
  "rank": 1,
  "precId": "630277",
  "caseNo": "2025두32673",
  "caseName": "부당해고구제재심판정취소",
  "court": "대법원",
  "decisionDate": "2026-08-12",
  "caseType": "일반행정",
  "decisionType": "판결",
  "precedentSource": "대법원",
  "bodyAvailable": true,
  "summary": "[1] 근로계약 당사자 사이에 근로자가 정년에 도달하더라도 ...",
  "holdings": null,
  "referencedLaws": "[1] 근로기준법 제23조 ...",
  "textTruncated": false,
  "sourceUrl": "https://www.law.go.kr/LSW/precInfoP.do?precSeq=630277"
}
```

---

## Data source, attribution and terms

**Data source.** This Actor calls the official **OPEN LAW MCP** service of the Ministry of Government Legislation (법제처) National Law Information Center: `https://www.law.go.kr/lawmcp` (released 2026-11-30; v1.1.0 on 2026-12-17; 38 tools). It is a JSON-RPC 2.0 endpoint (HTTP POST, method `tools/call`) with **no login and no API key**. The tool response is a JSON string with Korean keys; this Actor renames the fields to English, converts dates to ISO format and adds a `rowType`/`query`/`fetchedAt` envelope — it does not alter the quoted legal text.

**Terms.** The National Law Information Center states that its law data is open to everyone and that **free use, including for commercial purposes, is guaranteed** under Korea's public data policy (public work license "Attribution required / 공공누리 제1유형"). The source — **법제처 국가법령정보센터 (law.go.kr)** — must be attributed: failing to credit the source, or crediting another institution, can be punished under the Copyright Act (Articles 137–138). Every row therefore keeps its law.go.kr `sourceUrl` (출처), and this README and the `SUMMARY` record carry the attribution notice.

**Not legal advice.** Per the Ministry's own notice, answers are based on the text of laws but specific cases should be discussed with a professional; the law information has no binding legal effect and is for reference only. Interpretation, application to a case and legal advice are outside this Actor's scope.

**Politeness.** The Ministry asks users not to make excessive calls in a short period (they may be treated as abnormal access). This Actor sends an honest User-Agent (`ApifyKoreanLawResearch/0.1 (+https://apify.com/upbeat_guidance)`), waits `requestDelayMs` (default 500 ms) between requests, retries HTTP 429 / 5xx / network errors with exponential backoff (honoring `Retry-After`) and never retries other 4xx or tool errors.

**Independent.** This Actor is an independent tool by `upbeat_guidance` and is not affiliated with or endorsed by 법제처.

### What this Actor does not provide

- **Legal advice, legal opinions or attorney referral**
- **English translations of statutes** — article text is the original Korean text from law.go.kr
- **Attached forms (별표·별지서식) full text, penalty schedules, ordinances, administrative rules, Constitutional Court decisions, statutory interpretations or administrative appeal decisions** — the MCP exposes those tools, but this Actor's current row types do not include them
- **Historical versions as of a past date** — rows describe the current in-force version (and, optionally, the earliest scheduled amendment); past-date article lookup is not included
- **Personal data, login, paid DART/company data, tender (나라장터) or financial data**
- **A real-time guarantee** — law.go.kr states that recent amendments may take time to appear; the MCP server may cache responses for up to a day

---

## Why law.go.kr OPEN LAW MCP (measured 2026-12-25)

| Candidate source | Works without a key? | Measured result (2026-12-25) | Decision |
|---|---|---|---|
| **법제처 OPEN LAW MCP** (`law.go.kr/lawmcp`) | **Yes — no login, no key** | HTTP 200 JSON-RPC; 38 tools; responses 0.4–2.0 s | **Used** |
| KONEPS / 나라장터 (`apis.data.go.kr`) | No | HTTP 401 `SERVICE_KEY_IS_NULL` (code 20); dummy key → HTTP 403 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR` (code 30). A data.go.kr account (Korean real-name sign-up) is required | Not used — key required |
| OpenDART (`opendart.fss.or.kr`) | No | No key → HTML page; `crtfc_key=dummy` → `{"status":"010","message":"등록되지 않은 인증키입니다."}` | Not used — key required |
| Bank of Korea ECOS | No | `{"RESULT":{"CODE":"INFO-100","MESSAGE":"인증키가 유효하지 않습니다..."}}` | Not used — key required |
| KOSIS | No | `{err:"11", errMsg:"유효하지 않은 인증KEY입니다."}` | Not used — key required |
| korea.kr (정책브리핑) RSS | – | HTTP 404 — RSS service discontinued 2026-07-01 (rights policy change) | Not available |
| law.go.kr DRF Open API (`www.law.go.kr/DRF/...`) | No (`OC` + IP/domain registration) | `OC=test` → "사용자 정보 검증에 실패하였습니다. ... 정확한 서버장비의 IP주소 및 도메인주소를 등록해 주세요." | Not used |

Apify Store competition (2026-12-25): Korean-law actors are rare — `kr-data/korea-law` (English statutes, 1 user/30 days, $0.002 + $0.005 per law text) and `dazzling_apse/korean-law-moleg-statute-precedent-rag-extractor` (0 users/30 days, $0.012 per item). By contrast KONEPS (~10 actors) and OpenDART (12 actors) are already crowded and every one of them needs a key or the operator's own embedded key.

---

## Pricing (pay per event)

- **`result-row` — $0.002 per dataset row** pushed in **live** mode (1,000 rows = $2): law cards, article texts, matched provisions, precedents and upcoming-change rows are all one event per row.
- **Not charged:** mock-mode rows, failed or skipped queries, empty results, and rows dropped after the charge limit is reached.
- Apify's synthetic **`apify-actor-start`** event ($0.00005 per run start) is added by the platform and applies to mock runs too.

Examples: 10 laws + 10 upcoming-change rows = 20 rows ≈ $0.04. One law + one article + 3 situation results + 3 precedent rows (with detail) = 8 rows ≈ $0.016.

---

## Limitations

- `lawNames` resolves to **one** law per name (exact name → official abbreviation → first search hit). Use `articleCitations` or `situationQueries` for broader discovery.
- `situationQueries` is an official semantic search and returns up to 30 candidate provisions internally; the Actor keeps the top `maxResultsPerQuery` (ranked by relevance) and does **not** judge whether a provision actually fits your case.
- `precedentQueries` results are ordered by decision date (newest first), not by relevance; narrow them with `precedentCourt`, `precedentDateFrom`/`precedentDateTo` or use `precedentSearchIn: "fullText"`.
- Some precedents have no full text on law.go.kr (`bodyAvailable: false`, e.g. records sourced from the National Tax Service system). `includePrecedentDetail` skips those.
- `holdings` (판결요지) is `null` for some precedents in the source data; it is not generated.
- `includeUpcomingChanges` describes the **earliest** scheduled amendment only (per law) — other scheduled dates are still listed in the law row's `upcomingChanges[]`.
- `articleCitations` supports only article numbers (`제N조[의M]`), not 별표, 부칙 or paragraph-level lookups; only the article's full text (본문 + 항) is returned.
- `mst` is `null` on `article` rows because `get_article` does not return one.
- Dates are normalized to `YYYY-MM-DD`; text is kept as published (Korean), not translated.
- Very large inputs take time: one MCP request is made per query (plus one per law/upcoming-change and one per precedent detail). At the default 500 ms delay, 100 queries take about a minute. The default run timeout is 15 minutes.

---

## Local development

```bash
cd apify-actors/korean-law-research
python -m compileall -q src/
python -m unittest discover -s tests -v      # 139 tests, no network
```

Project layout:

```
.actor/actor.json            Apify actor definition
.actor/input_schema.json     14 input fields with descriptions
.actor/output_schema.json    results (dataset) + SUMMARY (key-value store)
.actor/dataset_schema.json   46 fields + 6 views (overview/laws/articles/precedents/changes/all)
.actor/pay_per_event.json    result-row $0.002
src/core.py                  MCP JSON-RPC client, normalization, citation parser, mock data, summary (stdlib only)
src/main.py                  Apify entry point (process() is callback-injected for tests)
tests/                       139 stdlib unittest cases + mock_input.json
```

---

## Attribution

Law data © **법제처 (Ministry of Government Legislation), National Law Information Center** — `https://www.law.go.kr`. Used under Korea's public data policy (commercial use allowed, attribution required). Source links are preserved on every row.
