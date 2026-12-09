from pathlib import Path
import json
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
PAGES = {
    "2A": ("/research/tac-technical-analysis-lesson-02A-candlesticks-2026-12-08.html", "K 線型態與市場心理（上）：單根 K 線與雙 K 組合", 1),
    "2B": ("/research/tac-technical-analysis-lesson-02B-chart-patterns-2026-12-08.html", "K 線型態與市場心理（下）：反轉、整理與突破", 2),
}
OUT = Path("artifacts/technical-analysis-lesson-02-browser-qa")
OUT.mkdir(parents=True, exist_ok=True)
results, console_errors, page_errors, failed_requests = [], [], [], []

def record(name, ok, detail=None):
    results.append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    if not ok:
        raise AssertionError(f"{name}: {detail}")

with sync_playwright() as p:
    browser = p.chromium.launch()
    for lesson, (path, expected_title, expected_charts) in PAGES.items():
        for label, width, height in [("desktop1440", 1440, 1000), ("mobile390", 390, 844), ("mobile320", 320, 800)]:
            context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1,
                                          is_mobile=label.startswith("mobile"), has_touch=label.startswith("mobile"))
            page = context.new_page()
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            page.on("requestfailed", lambda req: failed_requests.append({"url": req.url, "error": req.failure}))
            response = page.goto(BASE + path, wait_until="networkidle")
            record(f"{lesson}_{label}_http_200", response is not None and response.status == 200, response.status if response else None)
            record(f"{lesson}_{label}_title", page.title().startswith(expected_title), page.title())
            record(f"{lesson}_{label}_h1", page.locator("h1").count() == 1 and page.locator("h1").inner_text().strip() == expected_title)
            unit_count = page.locator(".tag").evaluate_all("(els) => els.filter(e => /^UNIT 0[1-7] ·/.test(e.innerText.trim())).length")
            record(f"{lesson}_{label}_seven_teaching_units", unit_count == 7, unit_count)
            if lesson == "2A":
                record(f"{lesson}_{label}_source_dataset_and_sha256", "Johnbrick123/sp500-data" in page.content() and "2804dfd6cc14ff0c2f0213882b25a6a03237cdc7b51c188daffafbae9cf1c01d" in page.content())
            else:
                body = page.locator("body").inner_text()
                record(f"{lesson}_{label}_source_and_traceability_limit_disclosed", "Yahoo Finance" in body and "SHA-256 未留存" in body and page.locator('a[href*="finance.yahoo.com/quote/NKE/history"]').count() == 1 and page.locator('a[href*="finance.yahoo.com/quote/ALK/history"]').count() == 1)
                images = page.locator(".source-image-card img")
                record(f"{lesson}_{label}_eight_source_screenshots_embedded_in_lessons", images.count() == 8, images.count())
                record(f"{lesson}_{label}_no_standalone_pattern_gallery", page.locator("#source-pattern-shots").count() == 0)
                record(f"{lesson}_{label}_no_handdrawn_pattern_svg_galleries", page.locator(".pattern-gallery svg, .pattern-figure svg").count() == 0)
                record(f"{lesson}_{label}_image_sources_attributed", page.locator(".source-image-card figcaption a[href]").count() == 8, page.locator(".source-image-card figcaption a[href]").count())
                record(f"{lesson}_{label}_no_pdf_iframes", page.locator("iframe").count() == 0, page.locator("iframe").count())
                images.evaluate_all("els => els.forEach(img => img.loading = 'eager')")
                page.wait_for_function("Array.from(document.querySelectorAll('.source-image-card img')).every(img => img.complete && img.naturalWidth > 0)", timeout=15000)
                image_sizes = images.evaluate_all("els => els.map(img => ({complete:img.complete,width:img.naturalWidth,height:img.naturalHeight}))")
                record(f"{lesson}_{label}_all_source_screenshots_loaded", len(image_sizes) == 8 and all(x["complete"] and x["width"] > 0 and x["height"] > 0 for x in image_sizes), image_sizes)
                image_content = images.evaluate_all("""els => els.map(img => {
                    const canvas = document.createElement('canvas');
                    canvas.width = 80; canvas.height = 45;
                    const ctx = canvas.getContext('2d', {willReadFrequently: true});
                    ctx.drawImage(img, 0, 0, 80, 45);
                    const data = ctx.getImageData(0, 0, 80, 45).data;
                    let foreground = 0;
                    for (let i = 0; i < data.length; i += 4) {
                        const r = data[i], g = data[i + 1], b = data[i + 2];
                        if (Math.max(r, g, b) < 170 || (Math.max(r, g, b) - Math.min(r, g, b) > 55 && Math.min(r, g, b) < 205)) foreground++;
                    }
                    return {foreground_sample_pixels: foreground};
                })""")
                record(f"{lesson}_{label}_all_source_screenshots_have_visible_diagram_content", len(image_content) == 8 and all(x["foreground_sample_pixels"] >= 12 for x in image_content), image_content)
            quizzes = page.locator(".quiz")
            record(f"{lesson}_{label}_five_quizzes", quizzes.count() == 5, quizzes.count())
            record(f"{lesson}_{label}_four_options_each", all(quizzes.nth(i).locator("button").count() == 4 for i in range(quizzes.count())))
            record(f"{lesson}_{label}_five_explanations", quizzes.count() == 5 and all(quizzes.nth(i).locator(".answer").count() == 1 for i in range(quizzes.count())))
            charts = page.locator(".chart-scroll")
            record(f"{lesson}_{label}_chart_count", charts.count() == expected_charts, charts.count())
            record(f"{lesson}_{label}_chart_overflow_contained",
                   all(page.locator(".chartbox").nth(i).evaluate("(e)=>e.scrollWidth >= e.clientWidth") for i in range(page.locator(".chartbox").count())),
                   page.locator(".chartbox").count())
            record(f"{lesson}_{label}_zoom_controls", page.locator(".chart-tools button").count() == expected_charts * 3,
                   page.locator(".chart-tools button").count())
            if label == "desktop1440":
                q = quizzes.first
                q.locator("button").first.click()
                record(f"{lesson}_quiz_feedback_after_click", bool(q.locator(".feedback").inner_text().strip()))
                record(f"{lesson}_quiz_explanation_after_click", q.locator(".answer").is_visible())
                record(f"{lesson}_quiz_options_disabled", all(q.locator("button").nth(i).is_disabled() for i in range(4)))
                tools = page.locator(".chart-tools").first
                before = page.locator(".chart-scroll svg").first.evaluate("(e)=>e.getBoundingClientRect().width")
                tools.locator("button").nth(1).click()
                after = page.locator(".chart-scroll svg").first.evaluate("(e)=>e.getBoundingClientRect().width")
                record(f"{lesson}_zoom_in_changes_chart_width", after > before, {"before": before, "after": after})
                page.screenshot(path=str(OUT / f"{lesson}-desktop-interactions.png"), full_page=True)
            overflow = page.evaluate("({width:innerWidth,scrollWidth:document.documentElement.scrollWidth})")
            record(f"{lesson}_{label}_no_document_horizontal_overflow", overflow["scrollWidth"] <= overflow["width"], overflow)
            page.screenshot(path=str(OUT / f"{lesson}-{label}.png"), full_page=True)
            context.close()
    record("no_console_errors", not console_errors, console_errors)
    record("no_page_errors", not page_errors, page_errors)
    record("no_failed_requests", not failed_requests, failed_requests)
    browser.close()

report = {"status":"PASS","test_count":len(results),"results":results,
          "console_errors":console_errors,"page_errors":page_errors,"failed_requests":failed_requests}
(OUT / "qa-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))