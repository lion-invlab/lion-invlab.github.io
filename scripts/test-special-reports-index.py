#!/usr/bin/env python3
"""Verify the published special-reports index matches generator ordering."""
from html.parser import HTMLParser
from pathlib import Path
import re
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
    html = (ROOT / "special-reports.html").read_text(encoding="utf-8")
    if html.count(START) != 1 or html.count(END) != 1:
        raise SystemExit("Special reports article markers are missing or duplicated.")
    region = html.split(START, 1)[1].split(END, 1)[0]
    existing_hrefs = re.findall(r'<a class="read-link" href="([^"]+)"', region)
    expected = [item[1] for item in module["load_articles"](existing_hrefs)]
    parser = ArticleTitles()
    parser.feed(region)
    if parser.titles != expected:
        raise SystemExit("Published index card order does not match generator metadata order.")
    required = [
        "看懂股價圖表：從零認識技術分析",
        "K 線型態與市場心理（上）：單根 K 線與雙 K 組合",
        "K 線型態與市場心理（下）：反轉、整理與突破",
        "成交量與價量關係實戰：用量能確認趨勢、突破與背離",
        "綜合基本面投資判讀：從企業體質到合理估值",
    ]
    missing = [title for title in required if title not in parser.titles]
    if missing:
        raise SystemExit("Required course article(s) missing from special-reports index: " + ", ".join(missing))
    # Do not impose a separate curated course sequence here. The existing
    # special-reports index order is intentional and must remain unchanged;
    # this test only verifies that generated and published order agree.
    print(f"PASS: {len(parser.titles)} cards match generator order; all required course articles are present.")
    
if __name__ == "__main__":
    main()
