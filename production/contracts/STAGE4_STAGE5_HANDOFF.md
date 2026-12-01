# Stage 4 → Stage 5 Handoff Contract
Version: 1.0
Date: 2026-12-01
Scope: Main production only. This contract defines the single canonical JSON interface consumed by Stage 5. It supplements, and does not replace, the Stage 4 and Stage 5 WRs.

## Authority and ownership
- Stage 4 authors the editorial payload and must follow this contract before collecting/writing content.
- Stage 5 Runner owns deterministic compatibility normalization and contract validation before invoking the Builder.
- Builder-specific legacy field names must not be pushed back onto Stage 4 as ad-hoc fixes. Stage 4 emits canonical fields below.
- The same Run only: run_id, report_date, trading_date, market_snapshot_sha256 and research_bundle_sha256 are mandatory bindings.
- Stage 4 must not change the frozen Stage 2 market snapshot or write run-state.json.

## Canonical top-level fields
Required:
- schema_version: string, "1.0"
- run_id, report_date (YYYY-MM-DD), trading_date (YYYY-MM-DD)
- market_snapshot_sha256, research_bundle_sha256 (64 lowercase hex)
- summary_points: exactly 3 objects, each with non-empty text
- focus_news: exactly 5 news objects
- headlines: exactly 10 news objects
- sentiment: non-empty substantive text, distinct from summary
- market_analysis: exactly political, policy_industry, macro, markets, strategy
- political_scan: checked_at, domains_checked, findings, and no_material_change_note when findings is empty
- observation: non-empty string or canonical object {heading,text,points}
- news_window_taipei and news_cutoff_taipei: "YYYY-MM-DD HH:MM" Taipei local time (no offset suffix)

## News object schema
Every focus_news/headlines item must include:
- title: non-empty string
- summary: non-empty string
- source: non-empty publisher name
- url: absolute HTTPS URL
- published_at_source: original displayed publication timestamp, unchanged
- source_timezone: explicit IANA/source timezone or "未標示"
- published_at_tw: Taipei-local "YYYY-MM-DD HH:MM" only when conversion is supported by a known source timezone; otherwise exact sentinel "無法換算（原文未標示時區）"
- checked_at: ISO-8601 timestamp including timezone
- Never infer a timezone from the publisher's country, URL, or the user's locale. Never treat page-updated time as publication time.
- A sentinel timestamp is a transparent unresolved metadata condition, not a claim that the item falls inside the report window. Stage 5 must retain the original timestamp and timezone note; editorial selection must not rely on an unconvertible timestamp to prove cutoff eligibility.

## Market-analysis source evidence schema
Each of the five layers must contain:
- paragraphs: non-empty array of non-empty strings
- sources: non-empty array of objects, each with label, url, status, and either published_at or checked_at
- label: source/publisher display name (do not use an ambiguous alias)
- url: absolute HTTPS URL
- status: one of VERIFIED, REFERENCE, PENDING; status describes evidence state and must not be fabricated to satisfy schema
- published_at: original publication timestamp when known; checked_at: ISO-8601 timestamp with timezone when publication time is unavailable
- A source with unresolved identity/time is not VERIFIED. Preserve uncertainty in text/receipt.

## Political scan
- checked_at: ISO-8601 timestamp with timezone
- domains_checked: exactly [us_policy, us_china, geopolitics, trade_sanctions, major_economies, energy_resources]
- findings: array
- If findings is empty, no_material_change_note is mandatory and substantive.
- Do not invent a finding or a timestamp to satisfy the contract.

## Stage 5 handling
- Before Builder invocation, validate all required keys, types, counts, URL schemes, timestamps, hashes and allowed status values.
- Normalize only deterministic aliases explicitly listed in the contract; preserve original fields and write the normalized copy to stage5-builder-data.json. Never mutate Stage 4's submitted editorial artifact.
- Invalid or ambiguous evidence is surfaced as PARTIAL / pending evidence, not silently upgraded to VERIFIED.
- Validation errors must identify exact JSON path and missing/invalid field in a machine-readable receipt.
- Builder's legacy timestamp/field requirements are handled in the Stage 5 adapter; Stage 4 must not guess Builder internals.
- Contract changes require synchronized updates to this document, Stage 4 WR, Stage 5 WR, adapter, and tests in one reviewed change.

## Required tests
- Valid weekday payload and Monday payload.
- Missing title/summary/url/publication timestamp.
- Unknown source timezone remains explicit sentinel and is never treated as Taipei timestamp.
- All 15 news records have canonical fields.
- Five layers each have valid source evidence.
- Missing label/status/time, non-HTTPS URL, invalid SHA, mismatched Run binding.
- No mutation of stage4-editorial-content.json; deterministic normalized copy only.
