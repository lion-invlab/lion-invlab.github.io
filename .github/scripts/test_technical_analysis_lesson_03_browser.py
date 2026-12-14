from pathlib import Path
import json
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
PATH = "/research/tac-technical-analysis-lesson-03-volume-price-2026-12-14.html"
TITLE = "成交量與價量關係實戰"
OUT = Path("artifacts/technical-analysis-lesson-03-browser-qa")
OUT.mkdir(parents=True, exist_ok=True)
results, console_errors, page_errors, failed_requests = [], [], [], []

def record(name, ok, detail=None):
    results.append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    if not ok:
        raise AssertionError(f"{name}: {detail}")

with sync_playwright() as p:
    browser = p.chromium.launch()
    for label, width, height in [("desktop1440",1440,1000),("mobile390",390,844),("mobile320",320,800)]:
        context = browser.new_context(viewport={"width":width,"height":height}, device_scale_factor=1,
                                      is_mobile=label.startswith("mobile"),has_touch=label.startswith("mobile"))
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type=="error" else None)
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on("requestfailed", lambda req: failed_requests.append({"url":req.url,"error":req.failure}))
        response = page.goto(BASE+PATH,wait_until="networkidle")
        record(f"{label}_http_200",response is not None and response.status==200,response.status if response else None)
        record(f"{label}_document_title",page.title().startswith(TITLE),page.title())
        record(f"{label}_one_h1",page.locator("h1").count()==1 and TITLE in page.locator("h1").inner_text())
        record(f"{label}_five_learning_units",page.locator("section.section").count()>=7,page.locator("section.section").count())
        imgs=page.locator("figure.diagram img")
        record(f"{label}_four_standalone_diagrams",imgs.count()==4,imgs.count())
        imgs.evaluate_all("els=>els.forEach(img=>img.loading='eager')")
        page.wait_for_function("Array.from(document.querySelectorAll('figure.diagram img')).every(i=>i.complete&&i.naturalWidth>0)",timeout=10000)
        image_state=imgs.evaluate_all("els=>els.map(i=>({src:i.getAttribute('src'),width:i.naturalWidth,height:i.naturalHeight,complete:i.complete}))")
        record(f"{label}_all_diagrams_loaded",len(image_state)==4 and all(x["complete"] and x["width"]>0 and x["height"]>0 and x["src"].startswith("/research/assets/technical-analysis-lesson-03/") for x in image_state),image_state)
        quizzes=page.locator(".quiz")
        record(f"{label}_five_quiz_questions",quizzes.count()==5,quizzes.count())
        record(f"{label}_three_options_each",quizzes.count()==5 and all(quizzes.nth(i).locator("button").count()==3 for i in range(5)))
        record(f"{label}_five_explanations",quizzes.count()==5 and all(quizzes.nth(i).locator(".answer").count()==1 for i in range(5)))
        if label=="desktop1440":
            q=quizzes.first
            q.locator("button").nth(1).click()
            record("quiz_correct_answer_feedback", "答對" in q.locator(".feedback").inner_text(),q.locator(".feedback").inner_text())
            record("quiz_explanation_shown",q.locator(".answer").is_visible())
            record("quiz_answers_disabled_after_selection",all(q.locator("button").nth(i).is_disabled() for i in range(3)))
            correct_options = [1, 1, 2, 0, 2]
            for i in range(1,5):
                quizzes.nth(i).locator("button").nth(correct_options[i]).click()
            record("quiz_score_updates",page.locator("#score").inner_text()=="目前得分：5／5",page.locator("#score").inner_text())
            page.screenshot(path=str(OUT/"lesson-03-desktop-quiz.png"),full_page=True)
        overflow=page.evaluate("({width:innerWidth,scrollWidth:document.documentElement.scrollWidth})")
        record(f"{label}_no_horizontal_overflow",overflow["scrollWidth"]<=overflow["width"],overflow)
        page.screenshot(path=str(OUT/f"lesson-03-{label}.png"),full_page=True)
        context.close()
    record("no_console_errors",not console_errors,console_errors)
    record("no_page_errors",not page_errors,page_errors)
    record("no_failed_requests",not failed_requests,failed_requests)
    browser.close()

report={"status":"PASS","test_count":len(results),"results":results,
        "console_errors":console_errors,"page_errors":page_errors,"failed_requests":failed_requests}
(OUT/"qa-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(report,ensure_ascii=False,indent=2))
