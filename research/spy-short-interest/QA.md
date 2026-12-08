# SPY Short Interest Risk Monitor｜QA

## Scope
- Add one chart entry to the TAC Interactive Charts index.
- Chart title: 風險監控－SPY 空頭未平倉比例
- Left axis: SPY short interest / same-date shares outstanding (%).
- Right axis: SPY NAV per share (USD).
- No QQQ data is included.

## Source and calculation checks
- Short-interest source: ChartMill SPY historical page.
- Denominator source: State Street SPDR S&P 500 ETF Trust NAV history file supplied by the user.
- Formula: Short Interest Shares / Shares Outstanding on the exact same Settlement Date × 100.
- Short-interest observations: 210 (2017-12-29 through 2026-11-13).
- Exact-date denominator matches: 209.
- Missing exact-date denominator: 1 (2017-12-29); intentionally omitted from the plotted percentage series and not estimated.
- NAV source file observations: 2,244 daily records (2018-01-02 through 2026-12-04).
- Chart NAV series: 108 monthly samples, each the last available observation in that calendar month. December 2026 is partial and ends at 2026-12-04.
- NAV values are sampled from original daily observations; no interpolation.

## Calculations
- All 209 denominator values were compared with the State Street NAV history file on the exact settlement date; maximum absolute difference: 0.
- All 209 percentages recomputed as short shares / exact-date shares outstanding × 100; maximum absolute difference from stored percentage: below 0.000000000000004 percentage points (floating-point precision).
- Latest short-interest ratio: 9.4327% on 2026-11-13.
- Latest NAV observation in chart: 728.44983 on 2026-12-04.

## Presentation and interaction
- Chart.js dual-axis line chart.
- Shared date axis; short-interest ratio on left Y axis, NAV on right Y axis.
- Time-range controls: 1Y, 3Y, 5Y, full history.
- Hover tooltip includes settlement date, ratio, short shares, denominator, and NAV.
- Legend toggles each series.

## Limitations / status
- Source data files were provided by the user and are not re-fetched by the chart page.
- NAV is shown as monthly samples to keep the dual-axis chart readable; the source file remains daily.
- Visual browser QA and deployed GitHub Pages QA have not yet been performed on this feature branch.
