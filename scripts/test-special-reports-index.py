#!/usr/bin/env python3
"""Verify the published special-reports index matches generator ordering."""
from html.parser import HTMLParser
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[1]
START = "<!-- TAC_AUTO_ARTICLES_START -->"
END = "<!-- TAC_AUTO_ARTICLES_END -->"

class ArticleTitles(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_article = False
        self.in_h2 = False
        self.current = []
        self.titles = []

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.in_article = True
        elif tag == "h2" and self.in_article:
            self.in_h2 = True
            self.current = []

    def handle_endtag(self, tag):
        if tag == "h2" and self.in_h2:
            self.titles.append("".join(self.current).strip())
            self.in_h2 = False
        elif tag == "article":
            self.in_article = False

    def handle_data(self, data):
        if self.in_h2:
            self.current.append(data)

def main():
    module = runpy.run_path(str(ROOT / "scripts" / "build-special-reports-index.py"))
    expected = [item[1] for item in module["load_articles"]()]
    html = (ROOT / "special-reports.html").read_text(encoding="utf-8")
    if html.count(START) != 1 or html.count(END) != 1:
        raise SystemExit("Special reports article markers are missing or duplicated.")
    region = html.split(START, 1)[1].split(END, 1)[0]
    parser = ArticleTitles()
    parser.feed(region)
    if parser.titles != expected:
        raise SystemExit("Published index card order does not match generator metadata order.")
    tech = "看懂股價圖表：從零認識技術分析"
    finance = "綜合基本面投資判讀：從企業體質到合理估值"
    if tech in parser.titles and finance in parser.titles:
        if parser.titles.index(tech) >= parser.titles.index(finance):
            raise SystemExit("Technical Analysis Lesson 1 must appear before Financial Statements Lesson 6.")
    print(f"PASS: {len(parser.titles)} cards match generator order; Technical Analysis Lesson 1 precedes Financial Statements Lesson 6.")

if __name__ == "__main__":
    main()
