"""FECTI 2026 vote board, rendered on the server.

Reads one FECTI category page and each project page, and serves an
HTML table of project names and votes.

The category page is slow (over 20 s by 2026-12-16) and its project list
does not change, so it is read only every LIST_SECONDS (900) with a long
timeout (LIST_TIMEOUT, 90 s). If that read fails, the last list is kept.
Each refresh reads only the project pages (PAGE_TIMEOUT, 20 s each).
A project page that fails keeps its last count. After a failed refresh
the app waits 30, 60, 120 ... up to 300 s before it tries again.

Cache: the data is kept for CACHE_SECONDS (30). After that, the next
request starts one background refresh and gets the old page at once.
Cache-Control tells Cloudflare and browsers to keep the page only for
the seconds left until the data expires, so a page is never older than
about CACHE_SECONDS plus one scrape.

The /votar/ link on FECTI casts a vote. This app never requests it.
The "Math" button opens that link in a new tab, so the visitor votes on
FECTI itself, under FECTI's own rules. /live/<id> re-reads only that one
project's count (cached LIVE_SECONDS), and the page shows "+1" only when
the count went up.

Python standard library only. Runs in the stock python:alpine image;
Terraform passes this file in as a Compose config.
"""
import html
import json
import os
import re
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ.get("FECTI_BASE", "https://fecti.cecierj.edu.br/mostra/2026")
CATEGORY = int(os.environ.get("FECTI_CATEGORY", "15"))
CACHE_SECONDS = int(os.environ.get("CACHE_SECONDS", "30"))
PORT = int(os.environ.get("PORT", "8080"))
WORKERS = int(os.environ.get("FETCH_WORKERS", "6"))
LIST_SECONDS = int(os.environ.get("LIST_SECONDS", "900"))
LIST_TIMEOUT = float(os.environ.get("LIST_TIMEOUT", "90"))
PAGE_TIMEOUT = float(os.environ.get("PAGE_TIMEOUT", "20"))
BACKOFF_MAX = int(os.environ.get("BACKOFF_MAX", "300"))
VOTE_PROJECT = int(os.environ.get("VOTE_PROJECT", "3440"))
VOTE_LABEL = os.environ.get("VOTE_LABEL", "Math")
VOTE_URL = os.environ.get("VOTE_URL", f"{BASE}/votar/{VOTE_PROJECT}")
LIVE_SECONDS = float(os.environ.get("LIVE_SECONDS", "3"))
UA = "fecti-votes/1.0 (+https://fecti.cf.lcamaral.com)"

LINK_RE = re.compile(r'<h2><a href="(%s/trabalho/(\d+))">' % re.escape(BASE))
CAT_TITLE_RE = re.compile(r"<h2>Categoria:\s*(.*?)</h2>", re.S)
TITLE_RE = re.compile(r'<div class="title">\s*<h2>(.*?)</h2>', re.S)
VOTES_RE = re.compile(r'/votar/\d+">.*?fa-heart"></i>(?:&nbsp;|\s)*(\d+)', re.S)


def log(msg):
    print(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {msg}",
          file=sys.stderr, flush=True)


def get(url, timeout=PAGE_TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def project(item):
    pid, url = item
    page = get(url)
    t, v = TITLE_RE.search(page), VOTES_RE.search(page)
    return {"id": int(pid), "name": clean(t.group(1)) if t else "?",
            "votes": int(v.group(1)) if v else None, "url": url}


class Index:
    """Project list and category name from the slow category page."""

    def __init__(self):
        self.items = None
        self.name = f"Categoria {CATEGORY}"
        self.at = 0.0

    def get(self):
        """Return (items, name, warning). Called from one refresh at a time."""
        if self.items and time.time() - self.at < LIST_SECONDS:
            return self.items, self.name, None
        t0 = time.time()
        try:
            page = get(f"{BASE}/categoria/{CATEGORY}", timeout=LIST_TIMEOUT)
            items = list(dict((pid, url) for url, pid in LINK_RE.findall(page)).items())
            if not items:
                raise RuntimeError("no projects found on the category page")
        except Exception as e:
            if not self.items:
                raise
            self.at = time.time() - LIST_SECONDS + 60  # retry the list in 60 s
            msg = f"lista de projetos: {type(e).__name__}: {e}"
            log(f"category page failed, keeping {len(self.items)} projects: {msg}")
            return self.items, self.name, msg
        title = CAT_TITLE_RE.search(page)
        self.items, self.at = items, time.time()
        if title:
            self.name = clean(title.group(1))
        log(f"category page: {len(items)} projects in {time.time() - t0:.1f}s")
        return self.items, self.name, None


INDEX = Index()


def scrape(old):
    """Return (data, warning). A project page that fails keeps its last row."""
    items, name, warning = INDEX.get()
    last = {r["id"]: r for r in old["projects"]} if old else {}

    def one(item):
        try:
            return project(item), None
        except Exception as e:
            if int(item[0]) in last:
                return last[int(item[0])], e
            raise

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(one, items))
    rows = [r for r, _ in results]
    failed = [e for _, e in results if e]
    if failed:
        log(f"{len(failed)} project pages failed, kept their last counts: "
            f"{type(failed[0]).__name__}: {failed[0]}")
        if len(failed) == len(rows):
            raise failed[0]
        warning = warning or f"{len(failed)} projeto(s) sem leitura nova"
    rows.sort(key=lambda r: (-(r["votes"] or 0), r["name"]))
    return {"category": CATEGORY, "category_name": name,
            "collected_at": time.time(), "projects": rows}, warning


class Cache:
    def __init__(self):
        self.data = None       # last good scrape
        self.prev = {}         # votes by id from the scrape before it
        self.error = None
        self.lock = threading.Lock()
        self.refreshing = False
        self.ready = threading.Event()   # set after the first scrape attempt
        self.failures = 0
        self.next_try = 0.0              # no new attempt before this time

    def age(self):
        return time.time() - self.data["collected_at"] if self.data else None

    def _refresh(self):
        try:
            t0 = time.time()
            new, warning = scrape(self.data)
            with self.lock:
                if self.data:
                    self.prev = {r["id"]: r["votes"] or 0 for r in self.data["projects"]}
                self.data, self.error = new, warning
                self.failures, self.next_try = 0, 0.0
            log(f"scraped {len(new['projects'])} projects in {time.time() - t0:.1f}s")
        except Exception as e:  # keep serving the last good data
            with self.lock:
                self.error = f"{type(e).__name__}: {e}"
                self.failures += 1
                wait = min(BACKOFF_MAX, 30 * 2 ** (self.failures - 1))
                self.next_try = time.time() + wait
            log(f"scrape failed ({self.failures} in a row, next try in {wait}s): {self.error}")
        finally:
            with self.lock:
                self.refreshing = False
            self.ready.set()

    def warm(self):
        """Start the first scrape at boot, so the first visitor does not wait."""
        with self.lock:
            if self.refreshing:
                return
            self.refreshing = True
        threading.Thread(target=self._refresh, daemon=True).start()

    def get(self):
        """Return (data, prev, error). Blocks only when there is no data yet."""
        if not self.ready.is_set():
            self.ready.wait(timeout=40)  # first scrape still running
        with self.lock:
            stale = self.data is None or self.age() >= CACHE_SECONDS
            start = stale and not self.refreshing and time.time() >= self.next_try
            if start:
                self.refreshing = True
            first = self.data is None
        if start:
            if first:
                self._refresh()
            else:
                threading.Thread(target=self._refresh, daemon=True).start()
        with self.lock:
            return self.data, dict(self.prev), self.error


CACHE = Cache()


class Live:
    """Fresh vote count of the one VOTE_PROJECT, shared by all visitors.

    At most one FECTI request per LIVE_SECONDS per app copy, however many
    visitors poll.
    """

    def __init__(self):
        self.lock = threading.Lock()     # held only during a FECTI read
        self.value = None
        self.at = 0.0

    def get(self):
        if self.value is not None and time.time() - self.at < LIVE_SECONDS:
            return self.value
        # One read at a time. Others get the last value instead of queueing.
        if not self.lock.acquire(blocking=self.value is None):
            return self.value
        try:
            if self.value is None or time.time() - self.at >= LIVE_SECONDS:
                row = project((str(VOTE_PROJECT), f"{BASE}/trabalho/{VOTE_PROJECT}"))
                self.value, self.at = row["votes"], time.time()
            return self.value
        finally:
            self.lock.release()


LIVE = Live()

PAGE = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<noscript><meta http-equiv="refresh" content="{refresh}"></noscript>
<title>FECTI 2026 · Votos</title>
<style>
:root {{ color-scheme: light dark; --accent: #e0245e; }}
body {{ font: 15px/1.4 -apple-system, system-ui, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1rem; }}
h1 {{ margin: 0 0 .25rem; font-size: 1.4rem; }}
.meta {{ color: #888; margin-bottom: 1rem; }}
.err {{ background: #fdd; color: #900; padding: .5rem .75rem; border-radius: 6px; margin-bottom: 1rem; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ text-align: left; padding: .45rem .5rem; border-bottom: 1px solid #8883; vertical-align: top; }}
th {{ font-size: .8rem; text-transform: uppercase; color: #888; }}
td.n {{ text-align: right; white-space: nowrap; width: 1%; font-variant-numeric: tabular-nums; }}
td.v {{ font-weight: 700; }}
tr:nth-child(-n+3) td.r {{ color: var(--accent); font-weight: 700; }}
a {{ color: inherit; text-decoration: none; }} a:hover {{ text-decoration: underline; }}
.bar {{ height: 4px; background: var(--accent); opacity: .6; border-radius: 2px; margin-top: 4px; }}
.up {{ color: #1a8f3a; font-weight: 600; }} .down {{ color: #c33; font-weight: 600; }}
footer {{ margin-top: 1.5rem; font-size: .85rem; color: #888; }}
.vote {{ position: relative; display: inline-flex; align-items: center; gap: .4rem; margin-left: .5rem;
  padding: .15rem .6rem .15rem .35rem; border-radius: 999px; background: #1a8f3a; color: #fff;
  font-size: .8rem; font-weight: 700; vertical-align: middle; text-decoration: none; }}
.vote:hover {{ background: #157a31; text-decoration: none; }}
.vote .glyph {{ display: inline-grid; place-items: center; width: 1.3em; height: 1.3em; border-radius: 50%;
  background: #fff; color: #1a8f3a; font-size: .95em; line-height: 1; }}
.vote.checking {{ opacity: .75; }}
.plus1 {{ position: absolute; left: 50%; bottom: 100%; transform: translateX(-50%);
  color: #1a8f3a; font-weight: 800; font-size: 1.3rem; pointer-events: none;
  animation: plus1 2.1s steps(8, end) forwards; }}
@keyframes plus1 {{ from {{ transform: translate(-50%, 0); opacity: 1; }}
  to {{ transform: translate(-50%, -2.6rem); opacity: 0; }} }}
</style></head><body>
<h1>FECTI 2026 · {category_name}</h1>
<div class="meta">{count} projetos · <b>{total}</b> votos · dados de <time datetime="{iso}">{when}</time> (UTC)</div>
{error}
<table><thead><tr><th>#</th><th>Votos</th><th>Δ</th><th>Projeto</th></tr></thead><tbody>
{rows}
</tbody></table>
<footer>Atualiza a cada {cache}s. Δ = mudança desde a leitura anterior.
Fonte: <a href="{source}" target="_blank" rel="noopener">fecti.cecierj.edu.br</a> ·
<a href="/votes.json">JSON</a></footer>
<script>
const CFG = {cfg};
{script}
</script>
</body></html>
"""


SCRIPT = r"""
// Reload every CFG.refresh s, but never while a vote check is running.
let checking = false;
let baseline = null;
function scheduleReload() {
  setTimeout(() => { if (checking) scheduleReload(); else location.reload(); }, CFG.refresh * 1000);
}
scheduleReload();

async function liveVotes() {
  const r = await fetch("/live/" + CFG.project, {cache: "no-store"});
  if (!r.ok) throw new Error("live " + r.status);
  return (await r.json()).votes;
}
async function refreshBaseline() {
  if (checking) return;
  try { baseline = await liveVotes(); } catch (e) {}
}
refreshBaseline();
setInterval(refreshBaseline, 10000);

function plusOne(btn) {
  const s = document.createElement("span");
  s.className = "plus1";
  s.textContent = "+1";
  s.addEventListener("animationend", () => s.remove());
  btn.appendChild(s);
}

// The link itself opens FECTI's vote page in a new tab (target=_blank).
// Here we only watch the count and play +1 when it really went up.
document.querySelectorAll("a.vote").forEach((btn) => {
  btn.addEventListener("click", async () => {
    if (checking) return;
    checking = true;
    btn.classList.add("checking");
    const start = baseline;
    try {
      for (let i = 0; i < 10; i++) {
        await new Promise((ok) => setTimeout(ok, 2000));
        let v;
        try { v = await liveVotes(); } catch (e) { continue; }
        if (start !== null && v > start) {
          baseline = v;
          const cell = document.querySelector('[data-votes="' + CFG.project + '"]');
          if (cell) cell.textContent = v;
          plusOne(btn);
          return;
        }
      }
    } finally {
      checking = false;
      btn.classList.remove("checking");
    }
  });
});
"""


def render(data, prev, error):
    rows = data["projects"]
    top = max((r["votes"] or 0 for r in rows), default=0) or 1
    out = []
    for n, r in enumerate(rows, 1):
        v = r["votes"] or 0
        d = v - prev[r["id"]] if r["id"] in prev else 0
        delta = (f'<span class="up">+{d}</span>' if d > 0 else
                 f'<span class="down">{d}</span>' if d < 0 else "")
        vote = ""
        if r["id"] == VOTE_PROJECT:
            vote = (f' <a class="vote" href="{html.escape(VOTE_URL)}" target="_blank" rel="noopener" '
                    f'title="Votar neste projeto (abre a FECTI numa nova aba)">'
                    f'<span class="glyph">∑</span>{html.escape(VOTE_LABEL)}</a>')
        out.append(
            f'<tr><td class="n r">{n}</td><td class="n v" data-votes="{r["id"]}">{v}</td>'
            f'<td class="n">{delta}</td>'
            f'<td><a href="{html.escape(r["url"])}" target="_blank" rel="noopener">'
            f'{html.escape(r["name"])}</a>{vote}'
            f'<div class="bar" style="width:{100 * v / top:.1f}%"></div></td></tr>')
    ts = datetime.fromtimestamp(data["collected_at"], timezone.utc)
    return PAGE.format(
        refresh=CACHE_SECONDS, cache=CACHE_SECONDS,
        category_name=html.escape(data["category_name"]),
        count=len(rows), total=sum(r["votes"] or 0 for r in rows),
        iso=ts.isoformat(timespec="seconds"), when=ts.strftime("%Y-%m-%d %H:%M:%S"),
        error=(f'<div class="err">Última leitura falhou ({html.escape(error)}). '
               f'Mostrando os dados anteriores.</div>' if error else ""),
        rows="\n".join(out), source=f"{BASE}/categoria/{CATEGORY}",
        cfg=json.dumps({"project": VOTE_PROJECT, "refresh": CACHE_SECONDS}),
        script=SCRIPT)


class Handler(BaseHTTPRequestHandler):
    server_version = "fecti-votes/1.0"
    sys_version = ""

    def _send(self, code, body, ctype, cache=None):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", cache or "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(b)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the visitor left, for example on a page reload

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            return self._send(200, "ok\n", "text/plain")
        if path == f"/live/{VOTE_PROJECT}":
            try:
                votes = LIVE.get()
            except Exception as e:
                log(f"live read failed: {type(e).__name__}: {e}")
                return self._send(502, '{"error": "fecti unavailable"}\n', "application/json")
            return self._send(200, json.dumps({"id": VOTE_PROJECT, "votes": votes}) + "\n",
                              "application/json")
        if path not in ("/", "/votes.json"):
            return self._send(404, "not found\n", "text/plain")
        data, prev, error = CACHE.get()
        if data is None:
            return self._send(503, f"FECTI indisponível: {error}\n", "text/plain; charset=utf-8")
        # Edge and browser keep it only until the data expires (1..CACHE_SECONDS).
        left = max(1, int(CACHE_SECONDS - (time.time() - data["collected_at"])))
        cache = f"public, max-age={left}, s-maxage={left}"
        if path == "/votes.json":
            body = json.dumps({**data, "error": error}, ensure_ascii=False, indent=2)
            return self._send(200, body, "application/json; charset=utf-8", cache)
        return self._send(200, render(data, prev, error), "text/html; charset=utf-8", cache)

    do_HEAD = do_GET

    def log_message(self, fmt, *args):
        if os.environ.get("ACCESS_LOG") == "1":
            log(f"{self.address_string()} {fmt % args}")


if __name__ == "__main__":
    log(f"listening on :{PORT}, category {CATEGORY}, cache {CACHE_SECONDS}s")
    CACHE.warm()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
