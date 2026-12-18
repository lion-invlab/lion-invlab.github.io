import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { chromium } from "playwright";

const htmlPath = path.resolve(process.argv[2] || "");
const outputPath = path.resolve(process.argv[3] || "production/runs/test-output/interaction-smoke.json");
const editorialPath = path.resolve(process.argv[4] || "");
if (!fs.existsSync(editorialPath)) throw new Error(`Stage 4 editorial source manifest not found: ${editorialPath}`);
const editorial = JSON.parse(fs.readFileSync(editorialPath, "utf8"));
const absenceMode = editorial.status === "SKIPPED_DEADLINE";
const editorialFocus = editorial.focus_news;
if (absenceMode) {
  if (editorial.error_code !== "DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT" || !editorial.absence_reason) {
    throw new Error("Stage 4 absence smoke requires the exact deadline error_code and reason");
  }
} else if (!Array.isArray(editorialFocus) || editorialFocus.length !== 5) {
  throw new Error("Stage 4 editorial source manifest must contain exactly five focus-news records");
}
if (!fs.existsSync(htmlPath)) throw new Error(`HTML review file not found: ${htmlPath}`);

const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const pageErrors = [];
page.on("pageerror", error => pageErrors.push(error.message));

try {
  await page.goto(pathToFileURL(htmlPath).href, { waitUntil: "domcontentloaded" });

  // The approved mother opens a fund-date reminder on DOMContentLoaded.
  // Dismiss this intentional modal before testing navigation and accordions,
  // otherwise it correctly intercepts pointer events meant for the page.
  const fundNotice = page.locator("#tac-fund-notice");
  const fundClose = page.locator("#tfn-close");
  if (await fundClose.count()) {
    try {
      await fundNotice.waitFor({ state: "visible", timeout: 2500 });
    } catch {}
    if (await fundNotice.isVisible()) {
      await fundClose.click();
      await fundNotice.waitFor({ state: "hidden", timeout: 2000 });
    }
  }

  // Unified MUSE desktop layout and light/dark theme are interactive at the
  // 1440px QA viewport. The layout must build before its theme toggle is tested.
  const desktopDashboard = page.locator(".tacd-dash");
  await desktopDashboard.waitFor({ state: "attached", timeout: 5000 });
  const themeToggle = page.locator("#tac-theme-toggle");
  if (await themeToggle.count() !== 1) throw new Error("desktop light/dark theme toggle missing");
  await themeToggle.click();
  if (await page.locator("html").getAttribute("data-tac-theme") !== "dark") {
    throw new Error("desktop theme toggle did not activate dark mode");
  }
  await themeToggle.click();
  if (await page.locator("html").getAttribute("data-tac-theme") !== "light") {
    throw new Error("desktop theme toggle did not restore light mode");
  }

  // The CNN score and white marker must share one 0..100 coordinate system.
  // Exercise 20/40/75 in Chromium so the mother's fixed left:23%!important
  // cannot silently override the generated marker position.
  const fearGreedMarkerTest = await page.locator(".cnn-fg-preview").evaluate(card => {
    const scoreNode = card.querySelector(".fg6-score");
    const scale = card.querySelector(".fg6-scale-wrap");
    const marker = card.querySelector(".fg6-marker");
    const statusNode = card.querySelector(".fg6-status");
    if (!scoreNode || !scale || !marker || !statusNode) throw new Error("CNN Fear & Greed score, scale, marker, or status missing");
    const displayedText = scoreNode.textContent.trim();
    const score = Number.parseFloat(displayedText);
    if (!Number.isFinite(score) || score < 0 || score > 100) {
      const markerHidden = getComputedStyle(marker).display === "none"
        && marker.getAttribute("aria-hidden") === "true"
        && !marker.hasAttribute("data-score")
        && !marker.hasAttribute("aria-label");
      const statusText = statusNode.textContent || "";
      if (!displayedText.includes("待確認") || !markerHidden || !statusText.includes("待確認")) {
        throw new Error("CNN Fear & Greed unavailable state must show 待確認 and hide the unbound marker");
      }
      return { status: "PENDING", displayed_text: displayedText, marker_hidden: true };
    }
    if (score < 0 || score > 100) {
      throw new Error("CNN Fear & Greed score is not a valid 0..100 number");
    }
    const inlineLeft = Number.parseFloat(marker.style.getPropertyValue("left"));
    if (marker.style.getPropertyPriority("left") !== "important" || Math.abs(inlineLeft - score) > 0.001) {
      throw new Error(`marker inline position does not match displayed score: score=${score}, left=${marker.style.left}`);
    }
    const dataScore = Number.parseFloat(marker.getAttribute("data-score") || "");
    const ariaLabel = marker.getAttribute("aria-label") || "";
    if (!Number.isFinite(dataScore) || Math.abs(dataScore - score) > 0.001) {
      throw new Error(`marker data-score does not match displayed score: score=${score}, data-score=${marker.getAttribute("data-score")}`);
    }
    if (!ariaLabel.includes(String(score)) || !/Fear and Greed score/i.test(ariaLabel)) {
      throw new Error(`marker accessibility label does not describe the displayed score: ${ariaLabel}`);
    }
    const measure = () => {
      const track = scale.getBoundingClientRect();
      const dot = marker.getBoundingClientRect();
      return ((dot.left + dot.width / 2 - track.left) / track.width) * 100;
    };
    const initialPosition = measure();
    if (Math.abs(initialPosition - score) > 1.25) {
      throw new Error(`rendered white marker is misaligned: score=${score}, position=${initialPosition.toFixed(2)}%`);
    }
    const synthetic = [];
    for (const testScore of [20, 40, 75]) {
      marker.style.setProperty("left", `${testScore}%`, "important");
      const position = measure();
      if (Math.abs(position - testScore) > 1.25) {
        throw new Error(`synthetic marker test failed: expected=${testScore}, position=${position.toFixed(2)}%`);
      }
      synthetic.push({ score: testScore, rendered_position_pct: Number(position.toFixed(2)) });
    }
    return { displayed_score: score, rendered_position_pct: Number(initialPosition.toFixed(2)), synthetic_tests: synthetic };
  });
  // Restore the generated score-bound position after synthetic coordinate tests.
  if (fearGreedMarkerTest.status !== "PENDING") {
    await page.locator(".cnn-fg-preview .fg6-marker").evaluate((marker, score) => {
      marker.style.setProperty("left", `${score}%`, "important");
    }, await page.locator(".cnn-fg-preview .fg6-score").textContent().then(t => Number.parseFloat(t.trim())));
  }

  // Navigation is locked to the approved mother. Monday and weekday mothers
  // have different anchor counts; compare the output against the selected mother.
  const templateKey = process.env.TEMPLATE_KEY || "weekday";
  const templateName = templateKey === "monday" ? "monday-mother-template.html" : "weekday-mother-template.html";
  const templatePath = path.resolve("production/templates", templateName);
  if (!fs.existsSync(templatePath)) throw new Error("approved mother template not found: " + templatePath);
  const templateHtml = fs.readFileSync(templatePath, "utf8");
  const templateNavTargets = await page.evaluate(html => {
    const doc = new DOMParser().parseFromString(html, "text/html");
    return Array.from(doc.querySelectorAll("nav.nav a[href^='#']")).map(a => a.getAttribute("href"));
  }, templateHtml);

  const nav = page.locator("nav.nav a[href^='#']");
  const navCount = await nav.count();
  if (navCount !== templateNavTargets.length) {
    throw new Error("expected " + templateNavTargets.length + " in-page navigation links from approved " + templateKey + " mother, got " + navCount);
  }
  const navTargets = [];
  for (let i = 0; i < navCount; i++) {
    const href = await nav.nth(i).getAttribute("href");
    const targetId = href.slice(1);
    if (await page.locator('[id="' + targetId + '"]').count() !== 1) {
      throw new Error("navigation target missing or duplicated: " + href);
    }
    navTargets.push(href);
  }
  if (JSON.stringify(navTargets) !== JSON.stringify(templateNavTargets)) {
    throw new Error("rendered navigation anchors differ from the approved mother template");
  }
  const earningsNav = page.locator('nav.nav a[href="#earnings"]');
  if (await earningsNav.count() !== 1) throw new Error("財報行事曆 navigation anchor missing");
  await earningsNav.evaluate(el => el.click());
  if (await page.evaluate(() => location.hash) !== "#earnings") {
    throw new Error("navigation click did not move to #earnings");
  }

  async function toggleDetails(selector, iconSelector = null) {
    const details = page.locator(selector).first();
    if (await details.count() !== 1) throw new Error("missing details element: " + selector);

    // The first previous-week event/card is nested inside a collapsed outer
    // disclosure. Open that parent before checking the inner control.
    const ancestor = details.locator("xpath=ancestor::details").first();
    const hasAncestor = await ancestor.count() > 0;
    const ancestorBefore = hasAncestor ? await ancestor.evaluate(el => el.open) : null;
    if (hasAncestor && !ancestorBefore) {
      const outerSummary = ancestor.locator(":scope > summary").first();
      if (!(await outerSummary.isVisible()) || !(await outerSummary.boundingBox())) {
        throw new Error("outer disclosure summary missing: " + selector);
      }
      await outerSummary.click();
      if (!(await ancestor.evaluate(el => el.open))) {
        throw new Error("outer disclosure did not open: " + selector);
      }
    }

    const summary = details.locator(":scope > summary").first();
    const before = await details.evaluate(el => el.open);
    if (iconSelector) {
      const icon = details.locator(iconSelector).first();
      if (await icon.count() !== 1 || !(await icon.boundingBox())) {
        if (hasAncestor && !ancestorBefore) await ancestor.locator(":scope > summary").click();
        throw new Error("toggle icon missing or not visible: " + iconSelector);
      }
    }
    if (!(await summary.isVisible())) throw new Error("accordion summary is not visible: " + selector);
    await summary.click();
    const after = await details.evaluate(el => el.open);
    if (after === before) throw new Error("summary did not toggle details: " + selector);
    await summary.click();
    const restored = await details.evaluate(el => el.open);
    if (restored !== before) throw new Error("details did not restore original state: " + selector);

    if (hasAncestor && !ancestorBefore) {
      await ancestor.locator(":scope > summary").click();
      if (await ancestor.evaluate(el => el.open)) {
        throw new Error("outer disclosure did not return to collapsed state: " + selector);
      }
    }
    return { selector, before, after, restored, ancestor_was_open: ancestorBefore };
  }

  // Select the first earnings tab that actually contains a card. A valid
  // production week may have zero published cards, so selecting that empty tab
  // and then querying the first accordion would target a hidden card in another tab.
  const earningsGroups = page.locator("#earnings .week-earnings-panels > .calendar-status-group");
  const earningsTabIds = ["week-earnings-today", "week-earnings-upcoming", "week-earnings-published"];
  let earningsAccordionSelector = null;
  if (!absenceMode) {
    for (let i = 0; i < await earningsGroups.count(); i++) {
      const group = earningsGroups.nth(i);
      if (await group.locator("details.earnings-accordion").count() > 0) {
        await page.locator(`#earnings label[for="${earningsTabIds[i]}"]`).click();
        earningsAccordionSelector = `#earnings .week-earnings-panels > .calendar-status-group:nth-child(${i + 1}) details.earnings-accordion`;
        break;
      }
    }
    if (!earningsAccordionSelector) throw new Error("no earnings accordion available in any current-week tab");
  }

  // Select a non-empty economic-calendar tab before testing its accordion.
  // The default "today" tab can legitimately contain zero events while
  // published events live in the third, initially hidden panel.
  const economicGroups = page.locator("#calendar .week-econ-panels > .calendar-status-group");
  const economicTabIds = ["week-econ-today", "week-econ-upcoming", "week-econ-published"];
  let economicAccordionSelector = null;
  for (let i = 0; i < await economicGroups.count(); i++) {
    const group = economicGroups.nth(i);
    if (await group.locator("details.econ-event").count() > 0) {
      await page.locator(`#calendar label[for="${economicTabIds[i]}"]`).click();
      economicAccordionSelector = `#calendar .week-econ-panels > .calendar-status-group:nth-child(${i + 1}) details.econ-event`;
      break;
    }
  }
  if (!economicAccordionSelector) throw new Error("no economic accordion available in any current-week tab");

  const detailsTests = [];
  if (earningsAccordionSelector) {
    detailsTests.push(await toggleDetails(earningsAccordionSelector, ".earnings-accordion-toggle"));
  }
  detailsTests.push(await toggleDetails(economicAccordionSelector, ".econ-toggle, .econ-event-toggle"));

  // The desktop MUSE layout intentionally opens sector disclosures and hides
  // their summaries in favor of a two-column heatmap. Test the original
  // accordion interaction after the responsive layout tears down on mobile.
  await page.setViewportSize({ width: 390, height: 900 });
  await page.locator(".tacd-dash").waitFor({ state: "detached", timeout: 5000 });
  await page.locator("details.sector-collapse > summary").first().waitFor({ state: "visible", timeout: 5000 });
  detailsTests.push(await toggleDetails("details.sector-collapse"));

  let focusLinks = [];
  let headlineLinks = [];
  if (absenceMode) {
    for (const selector of ["#news-scan", "#sp500-earnings-health"]) {
      const target = page.locator(selector);
      if (await target.count() > 0 && !(await target.isHidden())) {
        throw new Error("Stage 4 absence mode must hide " + selector);
      }
    }
    if (!(await page.locator(".top-warning .editorial-absence-banner").isVisible())) {
      throw new Error("Stage 4 absence mode must show the prominent top warning");
    }
    const absenceText = await page.locator(".top-warning .editorial-absence-banner").innerText();
    if (!absenceText.includes(editorial.error_code) || !absenceText.includes(editorial.absence_reason)) {
      throw new Error("Stage 4 absence banner must retain exact error_code and reason");
    }
  } else {
      focusLinks = await page.locator("#global-focus .newsmeta a[href]").evaluateAll(
        nodes => nodes.map(a => a.href)
      );
      if (focusLinks.length !== 5) throw new Error(`expected 5 focus news links, got ${focusLinks.length}`);
      if (!focusLinks.every(url => /^https:\/\//i.test(url) && !url.includes("undefined"))) {
        throw new Error("focus news contains an invalid HTTPS source URL");
      }
      const allowedFocusSource = (url, record) => {
        try {
          const host = new URL(url).hostname.toLowerCase();
          const source = String(record?.source || "").toLowerCase();
          const primary = host === "hk.investing.com" || host === "www.investing.com"
            || host === "cnyes.com" || host.endsWith(".cnyes.com")
            || host === "reuters.com" || host.endsWith(".reuters.com")
            || host === "apnews.com" || host.endsWith(".apnews.com");
          const officialChina = (host === "gov.cn" || host.endsWith(".gov.cn"))
            && source.includes("中國政府網");
          const officialCanada = (host === "statcan.gc.ca" || host.endsWith(".statcan.gc.ca"))
            && source.includes("statistics canada");
          const officialUsLabor = ((host === "bls.gov" || host.endsWith(".bls.gov"))
            && (source.includes("bureau of labor statistics") || source.includes("bls")))
            || ((host === "dol.gov" || host.endsWith(".dol.gov"))
              && source.includes("u.s. department of labor"));
          const officialIsm = (host === "ismworld.org" || host.endsWith(".ismworld.org"))
            && source.includes("institute for supply management");
          const officialFederalReserve = (host === "federalreserve.gov" || host.endsWith(".federalreserve.gov"))
            && source.includes("federal reserve");
          const officialReleaseSyndication = (host === "prnewswire.com" || host.endsWith(".prnewswire.com"))
            && source.includes("institute for supply management");
          const reutersSyndication = source.includes("reuters") && (
            ((host === "yahoo.com" || host.endsWith(".yahoo.com")) && source.includes("yahoo"))
            || ((host === "marketscreener.com" || host.endsWith(".marketscreener.com"))
              && source.includes("marketscreener"))
            || ((host === "fidelity.com" || host.endsWith(".fidelity.com"))
              && source.includes("fidelity"))
          );
          const focusTaiwanCna = (host === "focustaiwan.tw" || host.endsWith(".focustaiwan.tw"))
            && source.includes("focus taiwan") && source.includes("中央社");
          const marketWatchOriginal = (host === "marketwatch.com" || host.endsWith(".marketwatch.com"))
            && source === "marketwatch";
          return primary || officialChina || officialCanada || officialUsLabor || officialIsm
            || officialFederalReserve || officialReleaseSyndication || reutersSyndication
            || focusTaiwanCna || marketWatchOriginal;
        } catch { return false; }
      };
      if (!focusLinks.every((url, index) =>
        url === editorialFocus[index]?.url && allowedFocusSource(url, editorialFocus[index]))) {
        throw new Error("focus news URL does not match its Stage 4 source attribution or approved source class");
      }
    
      headlineLinks = await page.locator("#headlines .newsmeta a[href]").evaluateAll(
        nodes => nodes.map(a => a.href)
      );
      if (headlineLinks.length !== 10) throw new Error(`expected 10 market headline links, got ${headlineLinks.length}`);
      if (!headlineLinks[9].startsWith("https://") || headlineLinks[9].includes("undefined")) {
        throw new Error("last market headline has an invalid source URL");
      }
  }

  const investingLinks = await page.locator('a[href^="https://hk.investing.com/"], a[href^="https://www.investing.com/"]').count();
  // Count every official Cnyes subdomain (news, mobile, and Anue), not one hostname only.
  const cnyesLinks = await page.locator('a[href*=".cnyes.com/"], a[href^="https://cnyes.com/"]').count();
  // Cnyes is a preferred source, not a mandatory source for every news window.
  // Require Cnyes links only when the accepted Stage 4 editorial manifest actually
  // attributes focus-news or headline records to Cnyes; never fabricate links just
  // to satisfy a fixed count. Investing.com remains independently required.
  const editorialNews = [
    ...(Array.isArray(editorialFocus) ? editorialFocus : []),
    ...(Array.isArray(editorial.headlines) ? editorial.headlines : [])
  ];
  const expectedCnyesLinks = editorialNews.filter(record => {
    try {
      const host = new URL(record.url).hostname.toLowerCase();
      return host === "cnyes.com" || host.endsWith(".cnyes.com");
    } catch { return false; }
  }).length;
  if (investingLinks < 10 || cnyesLinks < expectedCnyesLinks) {
    throw new Error(`source links unexpectedly low: Investing.com=${investingLinks}, Cnyes=${cnyesLinks}, expected from Stage 4 sources=${expectedCnyesLinks}`);
  }

  // Explicitly open the FOMC tab and verify the official Fed-officials agenda
  // at desktop and 320px mobile; the default screenshot only shows FedWatch.
  const fomcTab = page.locator('label[for="fed-live-tab-fomc"]');
  if (await fomcTab.count() !== 1) throw new Error("FOMC tab label missing");
  await fomcTab.click();
  if (!(await page.locator("#fed-live-tab-fomc").isChecked())) {
    throw new Error("FOMC tab radio did not become checked");
  }
  const fomcPanel = page.locator(".fed-live-panel.fed-live-fomc");
  if (!(await fomcPanel.isVisible())) throw new Error("FOMC panel did not become visible");
  const agenda = fomcPanel.locator(".fc-fomc-weekly-events");
  if (await agenda.count() !== 1 || !(await agenda.isVisible())) {
    throw new Error("本週聯準會官員行程 block missing or hidden");
  }
  // Validate the agenda against this Run's authoritative current-week calendar.
  // Do not hard-code a prior week's speaker/date: a genuinely empty current week
  // must render the approved empty state rather than replaying stale events.
  const htmlReportDate = path.basename(htmlPath).match(/(\d{4}-\d{2}-\d{2})/)?.[1];
  const datedCalendarPath = htmlReportDate
    ? path.join(path.dirname(htmlPath), `calendar-${htmlReportDate}.json`)
    : null;
  const defaultCalendarPath = path.join(path.dirname(htmlPath), "calendar.json");
  const calendarPath = datedCalendarPath && fs.existsSync(datedCalendarPath)
    ? datedCalendarPath : defaultCalendarPath;
  if (!fs.existsSync(calendarPath)) throw new Error("Run-scoped calendar.json missing for Fed agenda QA");
  const calendarDoc = JSON.parse(fs.readFileSync(calendarPath, "utf8"));
  const weekStart = String(calendarDoc.week_start || "").slice(0, 10);
  const weekEnd = String(calendarDoc.week_end || "").slice(0, 10);
  const speakerPattern = /Fed|Federal Reserve|Waller|Bowman|Goolsbee|Barkin|Logan|Schmid|Jefferson|Barr|Daly|Hammack|Williams/i;
  const expectedFedEvents = (calendarDoc.events || []).filter(event => {
    const eventDate = String(event.date || "").slice(0, 10);
    return speakerPattern.test(String(event.name || ""))
      && weekStart <= eventDate && eventDate <= weekEnd
      && String(event.status || "upcoming").toLowerCase() !== "cancelled";
  }).sort((a, b) => String(a.date).localeCompare(String(b.date)));
  const agendaRows = agenda.locator('.fc-fomc-weekly-event:not([data-fed-event-template="true"])');
  const actualAgendaCount = await agendaRows.count();
  if (actualAgendaCount !== expectedFedEvents.length) {
    throw new Error(`Fed agenda row count mismatch: expected=${expectedFedEvents.length}, actual=${actualAgendaCount}`);
  }
  const agendaEmpty = agenda.locator(".fc-fomc-weekly-events-empty");
  if (expectedFedEvents.length === 0) {
    if (!(await agendaEmpty.isVisible())) throw new Error("Fed agenda empty-state missing for a week with no verified official events");
  } else {
    if (await agendaEmpty.isVisible()) throw new Error("Fed agenda empty-state visible despite verified official events");
    for (let i = 0; i < expectedFedEvents.length; i++) {
      const expected = expectedFedEvents[i];
      const row = agendaRows.nth(i);
      const rowText = (await row.innerText()).replace(/\s+/g, " ").trim();
      const iso = String(expected.date || "");
      const datePart = iso.slice(0, 10);
      const [year, month, day] = datePart.split("-").map(Number);
      const weekday = ["日", "一", "二", "三", "四", "五", "六"][new Date(Date.UTC(year, month - 1, day)).getUTCDay()];
      const time = iso.match(/T(\d{2}:\d{2})/)?.[1] || "00:00";
      const status = ["released", "published", "completed"].includes(String(expected.status || "").toLowerCase()) ? "已發表" : "預定";
      const expectedDateLabel = `${status}｜${month}/${day} ${weekday} ${time}`;
      if (!rowText.includes(expectedDateLabel) || !rowText.includes(String(expected.name || ""))) {
        throw new Error("Fed agenda event content mismatch: " + rowText);
      }
      const agendaSource = row.locator("a.fc-fomc-weekly-event-source[href]");
      const href = await agendaSource.getAttribute("href");
      if (await agendaSource.count() !== 1 || !String(href || "").startsWith("https://")
          || href !== String(expected.source_url || "")) {
        throw new Error("Fed agenda source link missing or mismatched");
      }
    }
  }

  const fedAgendaLayouts = [];
  const visualDir = "production/runs/visual";
  fs.mkdirSync(visualDir, { recursive: true });
  for (const width of [1440, 412, 390, 360, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const metrics = await agenda.evaluate(node => {
      const rect = node.getBoundingClientRect();
      const row = node.querySelector('.fc-fomc-weekly-event:not([data-fed-event-template="true"])');
      const empty = node.querySelector(".fc-fomc-weekly-events-empty");
      const emptyRect = empty?.getBoundingClientRect();
      const base = {
        viewport_width: window.innerWidth,
        document_width: document.documentElement.scrollWidth,
        agenda_left: rect.left,
        agenda_right: rect.right,
        agenda_width: rect.width,
        has_event_row: Boolean(row),
        empty_width: emptyRect?.width || 0,
        empty_client_width: empty?.clientWidth || 0,
        empty_scroll_width: empty?.scrollWidth || 0
      };
      // A verified week may legitimately have no Fed speaker events. In that
      // case the approved empty state is the content to measure; never
      // dereference a missing event row or fabricate a placeholder event.
      if (!row) return base;
      const rowRect = row.getBoundingClientRect();
      const date = row.querySelector(".fc-fomc-weekly-event-date");
      const content = row.querySelector(":scope > div:last-child");
      const dateRect = date?.getBoundingClientRect();
      const contentRect = content?.getBoundingClientRect();
      return {
        ...base,
        row_width: rowRect.width,
        row_client_width: row.clientWidth,
        row_scroll_width: row.scrollWidth,
        date_right: dateRect?.right || 0,
        date_bottom: dateRect?.bottom || 0,
        content_left: contentRect?.left || 0,
        content_top: contentRect?.top || 0,
        content_width: contentRect?.width || 0,
        content_client_width: content?.clientWidth || 0,
        content_scroll_width: content?.scrollWidth || 0
      };
    });
    if (metrics.document_width > width + 1 || metrics.agenda_right > width + 1) {
      throw new Error(`Fed agenda overflows viewport ${width}px: ${JSON.stringify(metrics)}`);
    }
    if (expectedFedEvents.length === 0) {
      const empty = agenda.locator(".fc-fomc-weekly-events-empty");
      if (metrics.has_event_row || !(await empty.isVisible())) {
        throw new Error(`Fed agenda should preserve its verified empty state at ${width}px: ${JSON.stringify(metrics)}`);
      }
      if (metrics.empty_width < 50 || metrics.empty_scroll_width > metrics.empty_client_width + 1) {
        throw new Error(`Fed agenda empty state is squeezed or overflows at ${width}px: ${JSON.stringify(metrics)}`);
      }
    } else {
      if (!metrics.has_event_row) throw new Error(`Fed agenda event row missing at ${width}px`);
      const stackedAtNarrowWidth = width <= 412;
      const dateContentOrderValid = stackedAtNarrowWidth
        ? metrics.date_bottom <= metrics.content_top + 1 && metrics.content_width >= 150
        : metrics.date_right <= metrics.content_left + 1;
      if (metrics.row_scroll_width > metrics.row_client_width + 1 ||
          metrics.content_scroll_width > metrics.content_client_width + 1 ||
          !dateContentOrderValid || metrics.content_width < 50) {
        throw new Error(`Fed agenda columns are squeezed or overflow at ${width}px: ${JSON.stringify(metrics)}`);
      }
    }
    await page.screenshot({ path: `${visualDir}/fed-fomc-${width}.png`, fullPage: true });
    fedAgendaLayouts.push(metrics);
  }
  if (fedAgendaLayouts.length !== 5) throw new Error("Fed official agenda was not checked at all five required viewports");

  if (pageErrors.length) throw new Error(`uncaught page errors: ${pageErrors.join(" | ")}`);

  const result = {
    status: "PASS",
    nav_count: navCount,
    nav_targets: navTargets,
    details_tests: detailsTests,
    focus_news_links: focusLinks.length,
    headline_links: headlineLinks.length,
    investing_links: investingLinks,
    cnyes_links: cnyesLinks,
    fear_greed_marker_test: fearGreedMarkerTest,
    fed_official_agenda_layout: fedAgendaLayouts,
    page_errors: pageErrors
  };
  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  fs.writeFileSync(outputPath, JSON.stringify(result, null, 2) + "\n", "utf8");
  console.log("Interaction smoke test: PASS");
  console.log(JSON.stringify(result));
} finally {
  await browser.close();
}