#!/usr/bin/env python3
"""Live FECTI vote board.

- A background loop scrapes the category every --interval seconds
  (with fecti_votes.fetch) and writes votes.html (an htmx fragment),
  votes.json and votes.csv into this folder.
- A local static server on 127.0.0.1:--port serves index.html, which
  polls votes.html with htmx.

The browser cannot read the FECTI site directly: it sends no CORS
headers. That is why this local script does the fetching.

Usage:
  python3 serve.py                       # category 15, every 60 s, port 8765
  python3 serve.py --interval 30 --open  # also open the page in the browser
"""
import argparse, csv, functools, html, http.server, json, os, subprocess, sys, threading, time

from fecti_votes import fetch

HERE = os.path.dirname(os.path.abspath(__file__))


def write_atomic(name, text):
    path = os.path.join(HERE, name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def render(rows, stamp, category, prev, interval, error=None):
    total = sum(r["votes"] or 0 for r in rows)
    top = max((r["votes"] or 0 for r in rows), default=1) or 1
    out = [
        f'<div class="meta">Categoria {category} · {len(rows)} projetos · '
        f'<b>{total}</b> votos · atualizado <time>{html.escape(stamp)}</time> · '
        f'busca a cada {interval}s</div>'
    ]
    if error:
        out.append(f'<div class="err">Última busca falhou: {html.escape(error)} '
                   f'(mostrando dados anteriores)</div>')
    out.append('<table><thead><tr><th>#</th><th>Votos</th><th>Δ</th>'
               '<th>Projeto</th></tr></thead><tbody>')
    for n, r in enumerate(rows, 1):
        v = r["votes"] or 0
        d = v - prev[r["id"]] if r["id"] in prev else 0
        delta = f'<span class="up">+{d}</span>' if d > 0 else (
            f'<span class="down">{d}</span>' if d < 0 else "")
        pct = 100 * v / top
        out.append(
            f'<tr><td class="rank">{n}</td><td class="votes">{v}</td>'
            f'<td class="delta">{delta}</td>'
            f'<td><a href="{html.escape(r["url"])}" target="_blank">'
            f'{html.escape(r["name"])}</a>'
            f'<div class="bar" style="width:{pct:.1f}%"></div></td></tr>')
    out.append("</tbody></table>")
    return "\n".join(out)


def save(rows, stamp, category):
    write_atomic("votes.json", json.dumps(
        {"category": category, "collected_at": stamp, "projects": rows},
        ensure_ascii=False, indent=2))
    path = os.path.join(HERE, "votes.csv")
    with open(path + ".tmp", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["rank", "id", "name", "votes", "url", "collected_at"])
        w.writeheader()
        for n, r in enumerate(rows, 1):
            w.writerow({"rank": n, **r, "collected_at": stamp})
    os.replace(path + ".tmp", path)


def loop(category, interval):
    prev, rows, stamp = {}, [], ""
    while True:
        try:
            new_rows, stamp = fetch(category, delay=0.2, log=False)
            # Delta = change since the previous successful fetch.
            write_atomic("votes.html", render(new_rows, stamp, category, prev, interval))
            save(new_rows, stamp, category)
            prev = {r["id"]: r["votes"] or 0 for r in new_rows}
            rows = new_rows
            print(f"{stamp}  {len(rows)} projects, "
                  f"{sum(r['votes'] or 0 for r in rows)} votes", file=sys.stderr)
        except Exception as e:  # keep serving the last good data
            print(f"fetch failed: {e}", file=sys.stderr)
            if rows:
                write_atomic("votes.html", render(rows, stamp, category, {}, interval, str(e)))
            else:
                write_atomic("votes.html", f'<div class="err">Busca falhou: {html.escape(str(e))}</div>')
        time.sleep(interval)


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", type=int, default=15)
    ap.add_argument("--interval", type=int, default=60, help="seconds between scrapes (min 15)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="open the page with macOS `open`")
    a = ap.parse_args()
    a.interval = max(a.interval, 15)

    if not os.path.exists(os.path.join(HERE, "votes.html")):
        write_atomic("votes.html", '<div class="meta">Carregando primeira busca…</div>')
    threading.Thread(target=loop, args=(a.category, a.interval), daemon=True).start()

    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", a.port), functools.partial(Handler, directory=HERE))
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Serving {url}  (Ctrl+C to stop)", file=sys.stderr)
    if a.open:
        subprocess.run(["open", url])
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
