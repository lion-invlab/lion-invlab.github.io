from pathlib import Path
import re, html, subprocess, tempfile
ROOT = Path(__file__).resolve().parents[1]
src = ROOT / 'research/tac-technical-analysis-lesson-02B-chart-patterns-2026-12-08.html'
s=src.read_text()
# Keep the original vector diagrams already authored for this lesson; their diagram labels are Traditional Chinese.
found=[]
for m in re.finditer(r'<div class="pattern-card">\s*<h3>(.*?)</h3>.*?(<svg.*?</svg>)',s,re.S):
    title=re.sub(r'<.*?>','',m.group(1)).strip()
    found.append((title,m.group(2)))
assert len(found)==17, len(found)
# Ten standalone Chinese-only image outputs, grouping the four continuation patterns and four gap types.
groups=[
 ('01-double-top','雙重頂｜看跌反轉',[0],'價格兩次測試相近高點；跌破中間回檔低點（頸線）後，型態才獲確認。'),
 ('02-double-bottom','雙重底｜看漲反轉',[1],'價格兩次測試相近低點；突破中間反彈高點（頸線）後，型態才獲確認。'),
 ('03-symmetrical-triangle','對稱三角形',[6],'高點逐步降低、低點逐步墊高，價格區間收斂；突破方向不預設，等待收盤確認。'),
 ('04-ascending-triangle','上升三角形',[4],'上方壓力大致水平，下方支撐逐步墊高；可能向任一方向突破，不能預設必漲。'),
 ('05-descending-triangle','下降三角形',[5],'下方支撐大致水平，上方壓力逐步降低；可能向任一方向突破，不能預設必跌。'),
 ('06-rising-wedge','上升楔形',[11],'高點與低點同步上移、波幅逐漸收窄；留意向下跌破，但仍須等待價格確認。'),
 ('07-head-and-shoulders-top','頭肩頂｜看跌反轉',[2],'中央頭部高於左右肩；價格有效跌破連接兩個回檔低點的頸線後，型態才完成。'),
 ('08-inverse-head-and-shoulders','頭肩底｜看漲反轉',[3],'中央頭部低於左右肩；價格有效突破連接兩個反彈高點的頸線後，型態才完成。'),
 ('09-flags-and-pennants','旗形與三角旗｜趨勢整理',[7,8,9,10],'急速推進後出現短暫整理：旗形呈平行通道，三角旗呈收斂結構；觀察整理後的有效突破。',['多頭旗形','空頭旗形','多頭三角旗','空頭三角旗']),
 ('10-gap-types','跳空缺口｜四種常見型態',[13,14,15,16],'缺口代表相鄰交易時段的價格區間出現跳空；須結合前置趨勢、位置與後續走勢判讀。',['一般缺口','突破缺口','延續缺口','竭盡缺口'])]
out = ROOT / 'research/tac-technical-analysis-lesson-02B-images'
out.mkdir(parents=True,exist_ok=True)
base_css='''
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;font-family:'Noto Sans CJK TC','Noto Sans TC',sans-serif;color:#17253a;background:#f4f6f9}
.canvas{width:1600px;height:900px;padding:54px 70px;background:linear-gradient(135deg,#fff 0%,#f6f8fb 100%);position:relative;overflow:hidden}
.kicker{font-size:22px;font-weight:800;color:#a72a35;letter-spacing:3px;margin-bottom:18px}.title{font-size:54px;font-weight:900;letter-spacing:1px;margin:0 0 18px;color:#182b45}.rule{height:5px;width:100%;background:linear-gradient(90deg,#b72d3b 0 16%,#dfe5ed 16% 100%);margin-bottom:32px}
.diagram{height:510px;display:grid;grid-template-columns:1fr;align-items:center;justify-items:center;background:#fff;border:2px solid #dce3ec;border-radius:24px;padding:28px 40px;box-shadow:0 10px 30px #12243a0d}
.diagram.multi{grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:12px;padding:20px 30px}.unit{width:100%;height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;min-width:0;min-height:0}.mini-label{font-size:20px;font-weight:900;color:#344a66;margin-bottom:5px}.unit svg{width:100%;height:100%;max-height:220px;overflow:visible}.diagram.multi .unit svg{max-height:170px}
.diagram:not(.multi) .unit svg{max-height:440px;max-width:1080px}
.caption{margin-top:30px;padding:24px 30px;background:#eef2f7;border-left:8px solid #b72d3b;border-radius:12px;font-size:27px;line-height:1.55;color:#26384f;font-weight:600}
.foot{position:absolute;bottom:24px;right:70px;color:#8a94a3;font-size:17px;letter-spacing:1px}
.pattern-card{width:100%;height:100%;background:transparent;border:0;border-radius:0;padding:0;display:flex;align-items:center;justify-content:center}
.pattern-card svg{display:block;width:100%;height:auto;max-height:100%}
.pattern-card .r{fill:none;stroke:#bd3544;stroke-width:2.3;stroke-dasharray:6 4}.pattern-card .g{fill:none;stroke:#20836d;stroke-width:2.3;stroke-dasharray:6 4}.pattern-card .o{fill:none;stroke:#bd8b36;stroke-width:2.3}.pattern-card .red{fill:#b42332;font-weight:700}.pattern-card .green{fill:#18745e;font-weight:700}.pattern-card text{font-family:'Noto Sans CJK TC','Noto Sans TC',sans-serif;font-size:11px;fill:#536276}.pattern-card .candle-up{stroke:#c62828;fill:#c62828}.pattern-card .candle-down{stroke:#16834c;fill:#16834c}
'''
for group in groups:
    slug,title,ids,caption,*rest=group
    labels=rest[0] if rest else []
    cards=[]
    for j,i in enumerate(ids):
        svg=found[i][1]
        # Normalize accessible label and strip any residual English from aria-label.
        svg=re.sub(r'aria-label="[^"]*"', 'aria-label="繁體中文價格型態示意圖"', svg)
        label=f'<div class="mini-label">{html.escape(labels[j])}</div>' if labels else ''
        cards.append('<div class="unit">'+label+'<div class="pattern-card">'+svg+'</div></div>')
    multi=' multi' if len(ids)>1 else ''
    page='''<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'''+base_css+'''</style></head><body><main class="canvas"><div class="kicker">技術分析｜型態辨識</div><h1 class="title">'''+html.escape(title)+'''</h1><div class="rule"></div><section class="diagram'''+multi+'''">'''+''.join(cards)+'''</section><div class="caption">'''+html.escape(caption)+'''</div><div class="foot">教學示意圖｜非實際報價</div></main></body></html>'''
    html_path=Path(tempfile.gettempdir())/(slug+'-render.html'); png_path=out/(slug+'.png')
    html_path.write_text(page)
    cmd=['google-chrome','--headless','--no-sandbox','--disable-gpu','--hide-scrollbars','--disable-dev-shm-usage','--run-all-compositor-stages-before-draw','--virtual-time-budget=5000',f'--screenshot={png_path}','--window-size=1600,900',f'file://{html_path}']
    subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60)
    print(png_path.name,png_path.stat().st_size)
