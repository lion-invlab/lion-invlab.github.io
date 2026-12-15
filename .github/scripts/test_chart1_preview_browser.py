#!/usr/bin/env python3
from __future__ import annotations
import json, os, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts" / "chart1-preview-visual-qa"
OUT.mkdir(parents=True, exist_ok=True)

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

os.chdir(ROOT)
server = ThreadingHTTPServer(("127.0.0.1", 8765), QuietHandler)
threading.Thread(target=server.serve_forever, daemon=True).start()
report = {"status": "FAIL", "checks": [], "console_errors": [], "page_errors": [], "failed_requests": []}

data_path = ROOT / "data" / "tac-chart1" / "chart1_quarterly.json"
data = json.loads(data_path.read_text(encoding="utf-8"))
if data.get("schema_version") != "1.0.0" or len(data.get("observations", [])) < 100:
    raise SystemExit("Chart 1 official data snapshot is missing or incomplete")
expected_series = {
    "gdp": "FRED:A191RO1Q156NBEA (BEA real GDP percent change from year ago)",
    "cpi": "FRED:CPIAUCSL (BLS CPI-U all items, seasonally adjusted)",
}
if data.get("series") != expected_series:
    raise SystemExit(f"Chart 1 data snapshot series identity mismatch: {data.get('series')}")
if data.get("latest_quarter") != data["observations"][-1]["quarter"]:
    raise SystemExit("Chart 1 latest_quarter does not match the final observation")
for item in data["observations"]:
    if not all(k in item for k in ("quarter", "date", "year", "gdp", "cpi")):
        raise SystemExit("Chart 1 observation schema mismatch")
    if not (-20 <= float(item["gdp"]) <= 25 and -10 <= float(item["cpi"]) <= 30):
        raise SystemExit(f"Chart 1 observation outside plausible sanity bounds: {item}")

def check(name, ok, detail=None):
    report["checks"].append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    if not ok:
        raise AssertionError(f"{name}: {detail}")

def validate(page, label, width):
    page.goto("http://127.0.0.1:8765/research/tac-chart1/chart1-preview.html", wait_until="domcontentloaded")
    page.wait_for_function("""() => {
      const s=document.querySelector('#chart-status');
      return (s && s.hidden) || (s && s.textContent.includes('資料載入失敗'));
    }""", timeout=90000)
    status = page.locator("#chart-status")
    check(label+"_official_data_loaded", status.evaluate("(e)=>e.hidden"), status.inner_text() if status.is_visible() else None)
    check(label+"_svg_rendered", page.locator("#quadrant-chart circle[data-index]").count() > 20)
    check(label+"_latest_values_populated", all(v not in ["—",""] for v in [page.locator("#gdp-latest").inner_text(),page.locator("#cpi-latest").inner_text(),page.locator("#quad-latest").inner_text()]))
    check(label+"_latest_quarter_consistent", page.locator("#asof").inner_text().split("｜")[0].endswith(page.locator("#selected-date").inner_text().split("｜")[0]))
    check(label+"_four_quadrant_labels", all(x in page.locator("#quadrant-chart").evaluate("(e)=>e.textContent || \"\"") for x in ["停滯性通膨","再通膨／過熱","通縮壓力／需求降溫","金髮女郎"]))
    method_text = "\\n".join(page.locator(".method").all_inner_texts())\n    check(label+"_source_method_visible", all(x in method_text for x in ["A191RO1Q156NBEA","CPIAUCSL","2.0%"]))
    check(label+"_range_controls", page.locator("[data-range]").count()==4)
    page.locator('[data-range="10"]').click()
    check(label+"_ten_year_window", page.locator("#quadrant-chart circle[data-index]").count() <= 44)
    page.locator('[data-range="all"]').click()
    all_count=page.locator("#quadrant-chart circle[data-index]").count()
    check(label+"_full_history_window", all_count > 100, all_count)
    slider=page.locator("#quarter-slider")
    slider.evaluate("(e)=>{e.value=Math.max(0,Number(e.max)-8);e.dispatchEvent(new Event('input',{bubbles:true}))}")
    check(label+"_quarter_slider_updates_readout", "Q" in page.locator("#selected-date").inner_text())
    page.locator("#reset").click()
    page.locator("#play").click()
    before=page.locator("#quarter-slider").input_value()
    page.wait_for_timeout(800)
    after=page.locator("#quarter-slider").input_value()
    check(label+"_cycle_playback_advances", after != before, {"before":before,"after":after})
    page.locator("#play").click()
    check(label+"_cycle_playback_pauses", page.locator("#play").inner_text().startswith("▶"))
    dims=page.evaluate("({scroll:document.documentElement.scrollWidth,client:document.documentElement.clientWidth,body:document.body.scrollWidth})")
    check(label+"_no_horizontal_overflow", dims["scroll"] <= width+1 and dims["body"] <= width+1, dims)
    page.screenshot(path=str(OUT/(label+".png")),full_page=True)
    return {"label":label,"viewport":width,"points":all_count,"latest":page.locator("#asof").inner_text(),"dimensions":dims}

with sync_playwright() as p:
    browser=p.chromium.launch()
    for label,width,height in [("desktop",1440,1000),("mobile",390,844)]:
        page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
        page.on("console",lambda msg: report["console_errors"].append(msg.text) if msg.type=="error" else None)
        page.on("pageerror",lambda err: report["page_errors"].append(str(err)))
        page.on("requestfailed",lambda req: report["failed_requests"].append({"url":req.url,"failure":req.failure}))
        result=validate(page,label,width)
        report.setdefault("viewports",[]).append(result)
        page.close()
    browser.close()

check("no_console_errors", not report["console_errors"], report["console_errors"])
check("no_page_errors", not report["page_errors"], report["page_errors"])
check("no_failed_requests", not report["failed_requests"], report["failed_requests"])
report["status"]="PASS"
(OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(report,ensure_ascii=False,indent=2))
server.shutdown()
