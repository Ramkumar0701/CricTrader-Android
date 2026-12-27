"""Read-only ProTrader247 scraper. Each category is loaded independently to avoid tab-state leakage."""
import os, re, hashlib
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright
from . import config
from .proxy_config import playwright_proxy
from .match_names import split_fixture_teams, normalize_team, format_fixture_name

ODDS_RE = re.compile(r"(?<![\d.])(?:[1-9]\d{0,3}(?:\.\d{1,3})?)(?![\d.])")
CELL_ODD_RE = re.compile(r"^\s*([1-9]\d{0,3}(?:\.\d{1,3})?)\s*$")
START_RE = re.compile(r"(?:Starts?\s+in\s+(?:\d+\s*(?:hrs?|hours?|mins?|minutes?|secs?|days?)\s*)+|Starts?\s+at\s+\d{1,2}:\d{2}(?:\s*(?:AM|PM))?|\b\d{1,2}:\d{2}\s*(?:AM|PM)?\b)", re.I)
def canonical_match_name(teams):
    """Normalise a fixture name independent of V/S vs spelling and spacing."""
    parts=re.split(r"\s+v\s*/\s*s\s*|\s+vs?\s+", teams, maxsplit=1, flags=re.I)
    if len(parts)==2:
        return "|".join(re.sub(r"[^a-z0-9]","",x.casefold()) for x in parts)
    return re.sub(r"[^a-z0-9]","",teams.casefold())


def parse_crex_over(text):
    """Parse CREX cricket notation (16.4 = 16 overs and 4 balls).

    Return a numeric value suitable for comparing a configured whole-over
    threshold. Ball digits must be 0..5; malformed values are rejected.
    """
    match = re.search(r"(?<!\d)(\d{1,3})(?:\.(\d))?(?!\d)", str(text or ""))
    if not match:
        return None
    whole = int(match.group(1))
    balls = int(match.group(2) or 0)
    if balls > 5:
        return None
    return whole + balls / 6.0


def parse_crex_match_completion(card_text, current_innings=None, current_over=None):
    """Return a conservative CREX format/completion assessment for a live fixture card."""
    text = str(card_text or "")
    fmt_match = re.search(r"\b(T20(?:I)?|Twenty\s*20|ODI|One\s*Day|Test(?:\s*Match)?)\b", text, re.I)
    fmt_raw = re.sub(r"\s+", " ", fmt_match.group(1)).upper() if fmt_match else ""
    if fmt_raw.startswith("T20") or "TWENTY" in fmt_raw:
        match_format = "T20"
    elif fmt_raw.startswith("ODI") or "ONE DAY" in fmt_raw:
        match_format = "ODI"
    elif fmt_raw.startswith("TEST"):
        match_format = "TEST"
    else:
        match_format = "UNKNOWN"
    result_signal = bool(re.search(r"\b(won by|match drawn|drawn|tied|no result|match abandoned|innings victory)\b", text, re.I))
    limit = 20 if match_format == "T20" else 50 if match_format == "ODI" else None
    innings_complete = bool(limit and current_innings == 2 and current_over is not None and current_over >= limit)
    return {
        "match_format": match_format,
        "match_completed": bool(result_signal or innings_complete),
        "completion_signal": "CREX result text" if result_signal else ("format overs completed" if innings_complete else ""),
    }


def infer_crex_innings(team_texts, active_flags, over_texts, card_text=""):
    """Infer the active innings from CREX's per-team 'Yet to bat' state.

    CREX markup has changed over time, so the text can live outside the
    `.team-score` node. Prefer per-team text; use the whole card only as a
    fallback and require a unique team with a readable over when possible.
    """
    yet_indices = [i for i, value in enumerate(team_texts)
                   if re.search(r"yet\s+to\s+bat", str(value or ""), re.I)]
    if len(yet_indices) == 1:
        batting_idx = 1 - yet_indices[0]
        return 1, batting_idx

    card_has_yet = bool(re.search(r"yet\s+to\s+bat", str(card_text or ""), re.I))
    if card_has_yet:
        readable = [i for i, value in enumerate(over_texts) if parse_crex_over(value) is not None]
        if len(readable) == 1:
            return 1, readable[0]
        active = [i for i, value in enumerate(active_flags) if value]
        if len(active) == 1:
            return 1, active[0]
        return 1, None

    active = [i for i, value in enumerate(active_flags) if value]
    if len(active) == 1:
        return 2, active[0]
    return None, None


class ProTraderScraper:
    def __init__(self):
        self.pw = self.browser = self.context = self.page = None
        self._browser_crashed = False

    def _on_page_crash(self):
        self._browser_crashed = True
        print("[SCRAPER] Chromium page crashed; browser will be restarted on the next refresh.", flush=True)

    @staticmethod
    def _is_browser_crash_error(exc):
        message = f"{type(exc).__name__}: {exc}".casefold()
        return any(token in message for token in (
            "targetclosederror", "page crashed", "browser has been closed",
            "browsercontext has been closed", "target page, context or browser has been closed",
            "page has been closed", "context has been closed",
        ))

    def start(self):
        # A crashed page can remain attached to a connected browser process.
        # Recreate the complete Playwright stack instead of reusing that page.
        healthy = False
        if self.pw is not None and self.browser is not None and self.page is not None and not self._browser_crashed:
            try:
                healthy = self.browser.is_connected() and not self.page.is_closed()
            except Exception:
                healthy = False
        if healthy:
            return
        if self.pw is not None or self.browser is not None:
            self.close()

        self.pw = sync_playwright().start()
        try:
            launch_args = ["--disable-dev-shm-usage"] if os.name != "nt" else []
            proxy = playwright_proxy()
            print(f"[SCRAPER] Launching Chromium (proxy={proxy['server'] if proxy else 'direct'})", flush=True)
            self.browser = self.pw.chromium.launch(headless=True, args=launch_args, proxy=proxy)
            self.context = self.browser.new_context(
                viewport={"width": 1440, "height": 950},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
            )
            self.page = self.context.new_page()
            self.page.set_default_timeout(12000)
            self.page.on("crash", self._on_page_crash)
            self._browser_crashed = False
        except Exception:
            self.close()
            raise

    def _click_text_in_region(self, label, *, x_min=None, x_max=None, y_max=None):
        """Click visible text by label while distinguishing sidebar from content tabs.

        ProTrader247 renders the left sidebar item as "In-play" and the central
        match filter as "IN-PLAY". Matching is case-insensitive, and the x-position
        is used to avoid clicking the wrong one.
        """
        loc = self.page.get_by_text(re.compile(rf"^\s*{re.escape(label)}\s*$", re.I))
        candidates = []
        for i in range(loc.count()):
            el = loc.nth(i)
            try:
                if not el.is_visible():
                    continue
                box = el.bounding_box()
                if not box:
                    continue
                x, y = box["x"], box["y"]
                if x_min is not None and x < x_min:
                    continue
                if x_max is not None and x > x_max:
                    continue
                if y_max is not None and y > y_max:
                    continue
                candidates.append((y, x, el))
            except Exception:
                continue
        for _, _, el in sorted(candidates, key=lambda item: (item[0], item[1])):
            try:
                el.click(timeout=4000)
                self.page.wait_for_timeout(900)
                return True
            except Exception:
                continue
        return False

    def _open_cricket_inplay(self):
        # The site has two different "In-play" controls: the left navigation
        # item and the central IN-PLAY/TODAY/TOMORROW filter. Open the sidebar
        # section first; then select the central filter for the requested data.
        if self._click_text_in_region("In-play", x_max=430, y_max=700):
            self.page.wait_for_timeout(900)
            return True
        # If already on the sports in-play page, the sidebar may not need a click.
        return "/sport" in self.page.url.lower()

    def _click_central_tab(self, label):
        """Wait for the exact requested central tab to become ACTIVE.

        Never infer active state from href: /sport is the In-play URL even when
        the user/site has selected Today. This caused category swapping.
        """
        wanted = re.sub(r"[^a-z]", "", label.casefold())
        tabs = self.page.locator("div.inPlayTab a.inTab")
        tabs.first.wait_for(state="visible", timeout=15000)
        target = None
        for i in range(tabs.count()):
            tab = tabs.nth(i)
            name = re.sub(r"[^a-z]", "", tab.inner_text(timeout=2000).casefold())
            if name == wanted:
                target = tab
                break
        if target is None:
            raise RuntimeError(f"Central {label} tab is absent from div.inPlayTab")
        if not re.search(r"\bactive\b", target.get_attribute("class") or "", re.I):
            target.click(timeout=8000)
        try:
            self.page.wait_for_function("""wanted => {
                const tabs = [...document.querySelectorAll('div.inPlayTab a.inTab')];
                return tabs.some(t => t.textContent.replace(/[^a-z]/gi,'').toLowerCase() === wanted
                    && t.classList.contains('active'));
            }""", arg=wanted, timeout=12000)
        except Exception as exc:
            raise RuntimeError(f"{label} tab did not become active") from exc
        self.page.wait_for_timeout(1100)
        return True

    def _assert_active_tab(self, label):
        wanted = re.sub(r"[^a-z]", "", label.casefold())
        actual = self.page.locator("div.inPlayTab a.inTab.active").all_inner_texts()
        if not any(re.sub(r"[^a-z]", "", t.casefold()) == wanted for t in actual):
            raise RuntimeError(f"Category changed while reading {label}; active tabs={actual}")


    def _third_back_odds_from_detail(self, url, teams):
        """Return each runner's third visible BACK price from its event page.

        The dashboard's match-list price is not sufficient for strategy decisions:
        the configured strategy explicitly trades the third BACK cell. If the
        event page or either runner cannot be identified uniquely, return None
        so monitoring will not act on an unverified fallback price.
        """
        parts = split_fixture_teams(teams)
        if len(parts) != 2 or not url or "/event-detail/" not in url.casefold():
            return None
        detail = None
        try:
            detail = self.context.new_page()
            detail.goto(url, wait_until="domcontentloaded", timeout=25000)
            detail.wait_for_timeout(1800)
            rows = detail.evaluate("""() => {
              const visible = el => {
                const r = el.getBoundingClientRect(), s = getComputedStyle(el);
                return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
              };
              return [...document.querySelectorAll('.runnerName')].filter(visible).map(nameEl => {
                let p = nameEl, row = null;
                for (let i=0; i<7 && p; i++, p=p.parentElement) {
                  row = p.querySelector('ul.oddsRow.runnerOdds, .oddsRow.runnerOdds');
                  if (row) break;
                }
                const backs = row ? [...row.querySelectorAll('li.back')].filter(visible) : [];
                const numericBacks = backs.map(x => {
                  const t = (x.innerText || x.textContent || '').trim();
                  const m = t.match(/(?:^|\\s)([1-9]\\d{0,2}(?:\\.\\d{1,3})?)(?:\\s|$)/);
                  return m ? m[1] : null;
                }).filter(Boolean);
                return {
                  name: (nameEl.innerText || nameEl.textContent || '').trim().split(/\\n|\\r/)[0].trim(),
                  backs: numericBacks
                };
              });
            }""")
            def norm(value):
                return normalize_team(value)
            wanted = [norm(x) for x in parts]
            result = []
            for target in wanted:
                exact = [r for r in rows if norm(r.get("name", "")) == target and len(r.get("backs", [])) >= 3]
                candidates = exact or [
                    r for r in rows
                    if norm(r.get("name", "")) and
                    (norm(r.get("name", "")) in target or target in norm(r.get("name", ""))) and
                    len(r.get("backs", [])) >= 3
                ]
                if len(candidates) != 1:
                    return None
                match = ODDS_RE.search(candidates[0]["backs"][2])
                if not match:
                    return None
                price = float(match.group(0))
                if price <= 1:
                    return None
                result.append(round(price, 2))
            return result if len(result) == 2 else None
        except Exception as exc:
            print(f"[SCRAPER] Third-BACK extraction failed for {teams}: {type(exc).__name__}: {exc}", flush=True)
            return None
        finally:
            if detail:
                try:
                    detail.close()
                except Exception:
                    pass

    def _extract_match_list_rows(self, category):
        """Fast structured extraction from ProTrader247's div.matchList cards."""
        raw_rows = self.page.evaluate("""() => {
          const clean = s => String(s || '').replace(/\\s+/g, ' ').trim();
          const items = [...document.querySelectorAll('div.matchList')].filter(el => {
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          });
          return items.map(el => {
            const nameEl = el.querySelector('.teamNameRow');
            const heading = nameEl ? nameEl.querySelector('h3.vsName') : el.querySelector('h3.vsName');
            const teamSpans = heading ? [...heading.querySelectorAll('span[data-toggle="tooltip"]')].map(sp => {
              const title = clean(sp.getAttribute('title'));
              return title || clean(sp.textContent);
            }).filter(Boolean) : [];
            const rawTeamText = clean((heading || nameEl || el).innerText || '');
            const rowText = clean(el.innerText || '');
            const backs = [...el.querySelectorAll('li.back')].map(x => clean(x.innerText || x.textContent || ''));
            const linkEl = el.querySelector('a[href*="event-detail"]');
            const href = linkEl ? (linkEl.getAttribute('href') || '') : '';
            return { teamSpans, rawTeamText, rowText, backs, href };
          });
        }""")
        out = []
        seen = set()
        for item in raw_rows:
            team_spans = [str(x).strip() for x in (item.get("teamSpans") or []) if str(x).strip()]
            raw_team_text = str(item.get("rawTeamText") or "").strip()
            row_text = str(item.get("rowText") or "").strip()
            if len(team_spans) >= 2:
                team_parts = [team_spans[0], team_spans[1]]
                teams = f"{team_parts[0]} vs {team_parts[1]}"
            else:
                cleaned_teams = re.sub(r"\s*V\s*/\s*S\s*", " vs ", raw_team_text, flags=re.I)
                cleaned_teams = re.split(r"\bstarts?\s+(?:in|at)\b|\b\d{1,2}:\d{2}\b", cleaned_teams, maxsplit=1, flags=re.I)[0].strip()
                team_parts = split_fixture_teams(cleaned_teams)
                if len(team_parts) != 2:
                    continue
                teams = f"{team_parts[0]} vs {team_parts[1]}"

            norm = canonical_match_name(teams)
            if not norm or norm in seen:
                continue
            seen.add(norm)
            key = hashlib.sha1((category + "|" + norm).encode()).hexdigest()[:16]

            href = str(item.get("href") or "").strip()
            url = urljoin(self.page.url, href) if href else ""
            if url and "/event-detail/" not in url.casefold():
                url = ""

            backs = [str(x).strip() for x in (item.get("backs") or [])]
            def _cell_price(value):
                m = CELL_ODD_RE.match(str(value or "").strip())
                if not m:
                    return None
                val = float(m.group(1))
                return round(val, 2) if val > 1 else None

            if len(backs) >= 3:
                candidate_cells = [backs[0], backs[-1]]
            else:
                candidate_cells = backs[:2]
            card_back = [p for c in candidate_cells if (p := _cell_price(c)) is not None]
            third_back = self._third_back_odds_from_detail(url, teams) if url else None
            display_odds = third_back or card_back

            start_match = START_RE.search(raw_team_text) or START_RE.search(row_text)
            start = start_match.group(0).strip() if start_match else ""
            over_match = re.search(r"\bover\s*[: ]\s*(\d{1,2}\.\d)\b|\((\d{1,2}\.\d)\)", row_text, re.I)
            over_text = next((g for g in over_match.groups() if g), None) if over_match else None
            current_over = None
            if over_text:
                try:
                    ov = float(over_text); whole = int(ov); ball = int(round((ov - whole) * 10))
                    if 0 <= ball <= 5:
                        current_over = whole + ball / 6.0
                except ValueError:
                    pass
            innings_match = re.search(r"\b(1st|first|2nd|second)\s*innings\b", row_text, re.I)
            current_innings = (1 if innings_match.group(1).lower() in ("1st", "first") else 2) if innings_match else None

            out.append({
                "match_key": key,
                "category": category,
                "teams": teams[:160],
                "team_names": team_parts if len(team_parts) == 2 else [],
                "current_over": current_over,
                "current_innings": current_innings,
                "odds": display_odds,
                "monitor_odds": third_back or [],
                "odds_verified": bool(third_back),
                "odds_source": "event_third_back" if third_back else ("match_list_display_only" if display_odds else "unavailable"),
                "status": "In-play" if category == "inplay" else "Upcoming today",
                "match_start": start or ("Live" if category == "inplay" else "Start time not detected"),
                "url": url,
                "source_url": url,
                "raw_text": row_text[:500],
            })
        return out

    def _extract(self, category):
        try:
            structured = self._extract_match_list_rows(category)
            if structured:
                return structured
        except Exception as exc:
            print(f"[SCRAPER] Structured matchList extraction failed for {category}: {type(exc).__name__}: {exc}", flush=True)

        cards = (self.page.locator(config.MATCH_CONTAINER_SELECTOR).all()
                 if config.MATCH_CONTAINER_SELECTOR else self.page.locator("div,li,tr,article").all())
        found=[]
        for card in cards:
            try:
                if not card.is_visible(): continue
                raw=card.inner_text(timeout=300)
                compact=re.sub(r"\s+"," ",raw).strip()
                if not 12 <= len(compact) <= 650: continue
                odds=list(dict.fromkeys(ODDS_RE.findall(compact)))
                if not odds: continue
                lines=[x.strip() for x in raw.splitlines() if x.strip()]
                teams=next((x for x in lines if re.search(r"\bV\s*/\s*S|\bvs?\.?\s+",x,re.I)),None)
                if not teams: continue
                # Keep category-specific status/time with the row; do not infer live from odds.
                start=next((x for x in lines if re.search(r"starts?\s+(?:in|at)|\b\d{1,2}:\d{2}\b",x,re.I)), "")
                found.append((len(compact),teams,odds,compact,card,start))
            except Exception:
                continue
        found.sort(key=lambda x:x[0])
        out=[]; seen=set()
        for _,teams,odds,raw,card,start in found:
            norm=canonical_match_name(teams)
            if norm in seen: continue
            seen.add(norm)
            key=hashlib.sha1((category+"|"+norm).encode()).hexdigest()[:16]
            href = None
            try:
                team_tokens = [normalize_team(x) for x in split_fixture_teams(teams)]
                # The odds cells and the clickable fixture row are sometimes siblings.
                # Walk upward from the exact row and inspect each ancestor's event links.
                ancestor = card
                for depth in range(7):
                    links = ancestor.locator("a[href*='event-detail']")
                    matching = []
                    for j in range(links.count()):
                        candidate = links.nth(j)
                        h = candidate.get_attribute("href") or ""
                        label = normalize_team(candidate.inner_text(timeout=250) or "")
                        if len(team_tokens) == 2 and all(t in label for t in team_tokens):
                            matching.append(h)
                    if matching:
                        href = matching[0]
                        break
                    if links.count() == 1:
                        href = links.first.get_attribute("href")
                        break
                    try:
                        ancestor = ancestor.locator("xpath=..")
                    except Exception:
                        break

                # Some templates render the event link elsewhere in the row.
                if not href:
                    anchors = self.page.locator("a[href*='event-detail']")
                    matching = []
                    for j in range(anchors.count()):
                        a = anchors.nth(j)
                        h = a.get_attribute("href") or ""
                        label = normalize_team(a.inner_text(timeout=250) or "")
                        if len(team_tokens) == 2 and all(t in label for t in team_tokens):
                            matching.append(h)
                    if len(matching) == 1:
                        href = matching[0]

                url = urljoin(self.page.url, href) if href else ""
                if url and "/event-detail/" not in url.casefold():
                    url = ""
            except Exception as exc:
                url = ""
                print(
                    f"[SCRAPER] Event-link extraction failed for {teams}: "
                    f"{type(exc).__name__}: {exc}",
                    flush=True,
                )
            third_back=self._third_back_odds_from_detail(url,teams) if url else None
            # v1.4 fallback: the match-list card itself already contains live prices.
            # Prefer its blue BACK cells (li.back); if class markup differs, use the
            # known first two numeric values from the working v1.4 extraction.
            card_back = []
            try:
                back_nodes = card.locator("li.back")
                for j in range(back_nodes.count()):
                    match = ODDS_RE.search(back_nodes.nth(j).inner_text(timeout=250))
                    if match and float(match.group(0)) > 1:
                        card_back.append(round(float(match.group(0)), 2))
            except Exception:
                pass
            if len(card_back) >= 2:
                card_fallback = [card_back[0], card_back[-1]]
            else:
                card_fallback = [round(float(x), 2) for x in odds[:2] if float(x) > 1]
            display_odds = third_back or (card_fallback if len(card_fallback) >= 2 else [])
            # Best-effort live state extraction from the match card. If the source
            # does not expose innings/over here, the monitor reports unavailable.
            over_match = re.search(r"\bover\s*[: ]\s*(\d{1,2}\.\d)\b|\((\d{1,2}\.\d)\)", raw, re.I)
            over_text = next((g for g in over_match.groups() if g), None) if over_match else None
            current_over = None
            if over_text:
                try:
                    ov = float(over_text); whole = int(ov); ball = int(round((ov-whole)*10))
                    if 0 <= ball <= 5: current_over = whole + ball / 6.0
                except ValueError: pass
            innings_match = re.search(r"\b(1st|first|2nd|second)\s*innings\b", raw, re.I)
            current_innings = None
            if innings_match:
                current_innings = 1 if innings_match.group(1).lower() in ("1st", "first") else 2
            team_parts = split_fixture_teams(teams)
            out.append({
                "match_key":key,"category":category,"teams":format_fixture_name(teams)[:160],
                "team_names":team_parts if len(team_parts)==2 else [],
                "current_over":current_over,"current_innings":current_innings,
                "odds":display_odds,"monitor_odds":third_back or [],"odds_verified":bool(third_back),
                "odds_source":"event_third_back" if third_back else ("match_list_display_only" if display_odds else "unavailable"),
                "status":"In-play" if category=="inplay" else "Upcoming today",
                "match_start":start or ("Live" if category=="inplay" else "Start time not detected"),
                "url":url,"source_url":url,"raw_text":raw[:500]
            })
        return out

    def _select_sport(self, sport):
        sport = str(sport or "cricket").casefold()
        if sport not in ("cricket", "tennis"):
            raise ValueError(f"Unsupported ProTrader sport: {sport!r}")
        title = "Tennis" if sport == "tennis" else "CRICKET"
        selectors = [f"li#{title} a", f"#{title} a", f"li#{title}"]
        last_error = None
        for selector in selectors:
            try:
                target = self.page.locator(selector).first
                target.wait_for(state="visible", timeout=12000)
                target.scroll_into_view_if_needed(timeout=3000)
                target.click(timeout=7000)
                self.page.wait_for_function("""sport => {
                  const li = document.querySelector(`li#${sport}`);
                  const a = li?.querySelector('a');
                  if (!li || !a) return false;
                  const cls = `${li.className || ''} ${a.className || ''}`.toLowerCase();
                  return cls.split(/\\s+/).includes('active') || a.getAttribute('aria-selected') === 'true';
                }""", arg=title, timeout=9000)
                return
            except Exception as exc:
                last_error = exc
        raise RuntimeError(
            f"Could not confirm ProTrader {sport.title()} selection: "
            f"{type(last_error).__name__ if last_error else 'unknown'}: {last_error}"
        )

    def _load_category(self, tab, category, sport=None):
        response = self.page.goto(config.BASE_URL, wait_until="domcontentloaded", timeout=35000)
        status = response.status if response is not None else None
        if status is not None and status >= 400:
            proxy_note = (
                "Check CRICTRADER_PROXY (must be an active India HTTP proxy)."
                if playwright_proxy()
                else "Set CRICTRADER_PROXY to an India HTTP proxy (site blocks non-India server IPs)."
            )
            raise RuntimeError(f"ProTrader returned HTTP {status} for {config.BASE_URL}. {proxy_note}")
        try:
            self.page.locator("div.inPlayTab a.inTab").first.wait_for(state="visible", timeout=15000)
        except Exception:
            self.page.wait_for_timeout(1400)
        self._select_sport(sport or getattr(self, "_requested_sport", "cricket"))
        if not self._open_cricket_inplay():
            raise RuntimeError("Could not open the left-side In-play section.")
        if not self._click_central_tab(tab):
            raise RuntimeError(
                f"Could not find central '{tab}' filter after opening the left-side In-play section."
            )
        self._assert_active_tab(tab)
        try:
            self.page.locator("div.matchList").first.wait_for(state="visible", timeout=4500)
        except Exception:
            pass
        self.page.wait_for_timeout(750)
        self._assert_active_tab(tab)
        result = self._extract(category)
        self._assert_active_tab(tab)
        return result

    def fetch_both(self, sport="cricket"):
        # Retry once only for a crashed/closed Chromium page. Normal selector,
        # navigation and site errors still surface to the service diagnostics.
        for attempt in range(2):
            try:
                self.start()
                self._requested_sport = sport
                # Independent fresh page navigation prevents Today content being mistaken for In-play.
                live=self._load_category("In-play","inplay")
                upcoming=self._load_category("Today","upcoming")
                live_keys={canonical_match_name(m["teams"]) for m in live}
                # A fixture must appear in exactly one section, even if source text differs.
                upcoming=[m for m in upcoming if canonical_match_name(m["teams"]) not in live_keys]
                if str(sport).casefold() == "tennis":
                    for item in live + upcoming:
                        item["sport"] = "tennis"
                        item["match_key"] = hashlib.sha1(("tennis|"+item["match_key"]).encode()).hexdigest()[:16]
                return live,upcoming
            except Exception as exc:
                if attempt == 0 and self._is_browser_crash_error(exc):
                    print(
                        f"[SCRAPER] Chromium crashed during match refresh; restarting browser and retrying once: "
                        f"{type(exc).__name__}: {exc}",
                        flush=True,
                    )
                    self.close()
                    continue
                raise
        return [], []


    def fetch_crex_state(self, crex_team1, crex_team2):
        """Fetch innings and current over from the CREX live-score cards.

        Team labels are supplied by the user exactly as displayed on CREX.
        A card is accepted only when both labels identify one unique fixture.
        """
        wanted = [normalize_team(crex_team1), normalize_team(crex_team2)]
        if not all(wanted):
            return {"available": False, "reason": "Enter both CREX team names."}
        page = None
        try:
            self.start()
            page = self.context.new_page()
            page.on("crash", self._on_page_crash)
            page.set_default_timeout(12000)
            page.goto("https://crex.com/cricket-live-score", wait_until="domcontentloaded", timeout=30000)
            # CREX is a client-rendered SPA; wait for its live-card container
            # instead of relying only on a short fixed sleep.
            try:
                page.locator("app-form-match-card, .match-card-wrapper").first.wait_for(
                    state="visible", timeout=3500
                )
            except Exception:
                page.wait_for_timeout(500)
            # CREX nests .match-card-wrapper inside app-form-match-card.
            # Query the outer custom element first to avoid counting each fixture twice.
            cards = page.locator("app-form-match-card")
            if cards.count() == 0:
                cards = page.locator(".match-card-wrapper")
            found = []
            for i in range(min(cards.count(), 100)):
                card = cards.nth(i)
                try:
                    if not card.is_visible():
                        continue
                    team_nodes = card.locator(".team-info .team")
                    if team_nodes.count() < 2:
                        team_nodes = card.locator(".team")
                    teams = []
                    active = []
                    overs = []
                    scores = []
                    team_texts = []
                    for j in range(min(team_nodes.count(), 2)):
                        node = team_nodes.nth(j)
                        name_loc = node.locator(".team-name")
                        name = (name_loc.first.inner_text(timeout=1000) if name_loc.count() else "").strip()
                        cls = (node.get_attribute("class") or "").lower()
                        # CREX may move 'Yet to bat' outside .team-score. Read the
                        # complete team row as well as its known child selectors.
                        is_inactive = "deactive" in cls or "inactive" in cls
                        ov_loc = node.locator(".total-overs")
                        ov_text = (ov_loc.first.inner_text(timeout=1000) if ov_loc.count() else "").strip()
                        score_loc = node.locator(".team-score")
                        score_text = (score_loc.first.inner_text(timeout=1000) if score_loc.count() else "").strip()
                        row_text = node.inner_text(timeout=1000).strip()
                        teams.append(name)
                        active.append(not is_inactive)
                        overs.append(ov_text)
                        scores.append(score_text)
                        team_texts.append(row_text)
                    if len(teams) != 2 or not all(teams):
                        continue
                    norms = [normalize_team(x) for x in teams]
                    exact_pair = all(any(w == n or w in n or n in w for n in norms) for w in wanted)
                    if not exact_pair:
                        continue
                    # Require unique team-to-side mapping, avoiding substring collisions.
                    mapping = []
                    for w in wanted:
                        hits = [idx for idx, n in enumerate(norms) if w == n or w in n or n in w]
                        if len(hits) != 1:
                            mapping = []
                            break
                        mapping.append(hits[0])
                    if len(mapping) != 2 or mapping[0] == mapping[1]:
                        continue
                    card_text = card.inner_text(timeout=1500)
                    current_innings, batting_idx = infer_crex_innings(
                        team_texts, active, overs, card_text
                    )
                    over_raw = overs[batting_idx] if batting_idx is not None else ""
                    current_over = parse_crex_over(over_raw)
                    # In innings 2, the non-active side is the completed first innings.
                    completed_innings_over = None
                    completed_over_text = ""
                    if current_innings == 2 and batting_idx is not None:
                        completed_idx = 1 - batting_idx
                        completed_over_text = overs[completed_idx]
                        completed_innings_over = parse_crex_over(completed_over_text)
                    completion = parse_crex_match_completion(card_text, current_innings, current_over)
                    match_format = completion["match_format"]
                    found.append({
                        "teams": teams, "current_innings": current_innings,
                        "current_over": current_over, "over_text": over_raw,
                        "completed_innings_over": completed_innings_over,
                        "completed_innings_over_text": completed_over_text,
                        "active_team": teams[batting_idx] if batting_idx is not None else "",
                        "match_format": match_format, "match_completed": completion["match_completed"],
                        "completion_signal": completion["completion_signal"],
                    })
                except Exception:
                    continue
            if len(found) == 1:
                return {"available": True, **found[0], "reason": "Unique CREX live card matched both entered team names."}
            if len(found) > 1:
                return {"available": False, "reason": f"Multiple CREX cards matched the supplied team names ({len(found)})."}
            return {
                "available": False,
                "reason": (
                    "No CREX live card matched both supplied team names "
                    f"(requested: {crex_team1!r} vs {crex_team2!r}). "
                    "Confirm both names exactly match the current CREX live-score card."
                ),
            }
        except Exception as exc:
            return {"available": False, "reason": f"CREX fetch error: {type(exc).__name__}: {exc}"}
        finally:
            if page:
                try: page.close()
                except Exception: pass

    def close(self):
        browser, playwright_instance = self.browser, self.pw
        self.pw = self.browser = self.context = self.page = None
        self._browser_crashed = False
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if playwright_instance is not None:
            try:
                playwright_instance.stop()
            except Exception:
                pass
