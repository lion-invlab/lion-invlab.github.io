from pathlib import Path
import json
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:8765"
PAGE_URL = f"{BASE_URL}/research/tac-technical-analysis-lesson-01-chart-basics-2026-12-02.html"
OUT = Path("artifacts/technical-analysis-lesson-01-browser-qa")
OUT.mkdir(parents=True, exist_ok=True)

results = []
console_errors = []
page_errors = []
failed_requests = []

def record(name, passed, detail=None):
    results.append({"name": name, "status": "PASS" if passed else "FAIL", "detail": detail})
    if not passed:
        raise AssertionError(f"{name}: {detail}")

with sync_playwright() as p:
    browser = p.chromium.launch()
    for label, width, height in [("desktop1440", 1440, 1000), ("mobile390", 390, 844), ("mobile320", 320, 800)]:
        context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on("requestfailed", lambda req: failed_requests.append({"url": req.url, "error": req.failure}))
        response = page.goto(PAGE_URL, wait_until="networkidle")
        record(f"{label}_http_200", response is not None and response.status == 200, response.status if response else None)
        record(f"{label}_correct_title", "看懂股價圖表" in page.title())
        record(f"{label}_main_heading", page.locator("h1").inner_text().strip() == "看懂股價圖表")
        quizzes = page.locator(".quiz")
        record(f"{label}_five_quiz_questions", quizzes.count() == 5, quizzes.count())
        record(f"{label}_four_options_each", all(quizzes.nth(i).locator("button").count() == 4 for i in range(quizzes.count())))
        record(f"{label}_five_explanations", page.locator(".quiz .answer").count() == 5)
        record(f"{label}_answers_hidden_initially", all(not quizzes.nth(i).locator(".answer").is_visible() for i in range(quizzes.count())))
        page.screenshot(path=str(OUT / f"{label}-initial.png"), full_page=True)
        if label == "desktop1440":
            first = quizzes.nth(0)
            first.locator("button").nth(1).click()
            record("quiz_correct_answer_feedback", "答對" in first.locator(".feedback").inner_text())
            record("quiz_correct_answer_explanation_visible", first.locator(".answer").is_visible())
            record("quiz_options_disabled_after_answer", all(first.locator("button").nth(i).is_disabled() for i in range(4)))
            second = quizzes.nth(1)
            second.locator("button").nth(0).click()
            record("quiz_wrong_answer_feedback", "答錯" in second.locator(".feedback").inner_text())
            record("quiz_wrong_answer_explanation_visible", second.locator(".answer").is_visible())
            page.screenshot(path=str(OUT / "desktop1440-quiz-interaction.png"), full_page=True)
        overflow = page.evaluate("({width: window.innerWidth, scrollWidth: document.documentElement.scrollWidth})")
        record(f"{label}_no_horizontal_overflow", overflow["scrollWidth"] <= overflow["width"], overflow)
        context.close()
    record("no_console_errors", len(console_errors) == 0, console_errors)
    record("no_page_errors", len(page_errors) == 0, page_errors)
    record("no_failed_requests", len(failed_requests) == 0, failed_requests)
    browser.close()

report = {
    "status": "PASS",
    "test_count": len(results),
    "results": results,
    "console_errors": console_errors,
    "page_errors": page_errors,
    "failed_requests": failed_requests,
}
(OUT / "qa-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
