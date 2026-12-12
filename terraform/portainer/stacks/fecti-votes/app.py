"""FECTI 2026 vote board, rendered on the server.

Reads one FECTI category page and each project page, and serves an
HTML table of project names and votes.

Cache: the data is kept for CACHE_SECONDS (30). After that, the next
request starts one background refresh and gets the old page at once.
Cache-Control tells Cloudflare and browsers to keep the page only for
the seconds left until the data expires, so a page is never older than
about CACHE_SECONDS plus one scrape.

The /votar/ link on FECTI casts a vote. This app never requests it.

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
UA = "fecti-votes/1.0 (+https://fecti.cf.lcamaral.com)"

LINK_RE = re.compile(r'<h2><a href="(%s/trabalho/(\d+))">' % re.escape(BASE))
CAT_TITLE_RE = re.compile(r"<h2>Categoria:\s*(.*?)</h2>", re.S)
TITLE_RE = re.compile(r'<div class="title">\s*<h2>(.*?)</h2>', re.S)
VOTES_RE = re.compile(r'/votar/\d+">.*?fa-heart"></i>(?:&nbsp;|\s)*(\d+)', re.S)


def log(msg):
    print(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {msg}",
          file=sys.stderr, flush=True)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def project(item):
    pid, url = item
    page = get(url)
    t, v = TITLE_RE.search(page), VOTES_RE.search(page)
    return {"id": int(pid), "name": clean(t.group(1)) if t else "?",
            "votes": int(v.group(1)) if v else None, "url": url}


def scrape():
    cat_page = get(f"{BASE}/categoria/{CATEGORY}")
    title = CAT_TITLE_RE.search(cat_page)
    items = list(dict((pid, url) for url, pid in LINK_RE.findall(cat_page)).items())
    if not items:
        raise RuntimeError("no projects found on the category page")
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(project, items))
    rows.sort(key=lambda r: (-(r["votes"] or 0), r["name"]))
    return {"category": CATEGORY,
            "category_name": clean(title.group(1)) if title else f"Categoria {CATEGORY}",
            "collected_at": time.time(), "projects": rows}


class Cache:
    def __init__(self):
        self.data = None       # last good scrape
        self.prev = {}         # votes by id from the scrape before it
        self.error = None
        self.lock = threading.Lock()
        self.refreshing = False

    def age(self):
        return time.time() - self.data["collected_at"] if self.data else None

    def _refresh(self):
        try:
            t0 = time.time()
            new = scrape()
            with self.lock:
                if self.data:
                    self.prev = {r["id"]: r["votes"] or 0 for r in self.data["projects"]}
                self.data, self.error = new, None
            log(f"scraped {len(new['projects'])} projects in {time.time() - t0:.1f}s")
        except Exception as e:  # keep serving the last good data
            with self.lock:
                self.error = f"{type(e).__name__}: {e}"
            log(f"scrape failed: {self.error}")
        finally:
            with self.lock:
                self.refreshing = False

    def get(self):
        """Return (data, prev, error). Blocks only when there is no data yet."""
        with self.lock:
            stale = self.data is None or self.age() >= CACHE_SECONDS
            start = stale and not self.refreshing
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

PAGE = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="{refresh}">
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
</body></html>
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
        out.append(
            f'<tr><td class="n r">{n}</td><td class="n v">{v}</td><td class="n">{delta}</td>'
            f'<td><a href="{html.escape(r["url"])}" target="_blank" rel="noopener">'
            f'{html.escape(r["name"])}</a>'
            f'<div class="bar" style="width:{100 * v / top:.1f}%"></div></td></tr>')
    ts = datetime.fromtimestamp(data["collected_at"], timezone.utc)
    return PAGE.format(
        refresh=CACHE_SECONDS, cache=CACHE_SECONDS,
        category_name=html.escape(data["category_name"]),
        count=len(rows), total=sum(r["votes"] or 0 for r in rows),
        iso=ts.isoformat(timespec="seconds"), when=ts.strftime("%Y-%m-%d %H:%M:%S"),
        error=(f'<div class="err">Última leitura falhou ({html.escape(error)}). '
               f'Mostrando os dados anteriores.</div>' if error else ""),
        rows="\n".join(out), source=f"{BASE}/categoria/{CATEGORY}")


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
            self.wfile.write(b)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            return self._send(200, "ok\n", "text/plain")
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
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
