# fecti-votes: scrape fails with TimeoutError (root cause)

Collected 2026-12-16 17:43–17:50 UTC by the pi agent `inv-fecti-cf-section`,
from the Mac on the LAN and over SSH to the three Docker hosts. Read-only:
no container, config or Cloudflare change.

## Request

User, 2026-12-16 (exact words): "Troubleshot analysis and root cause: Check if
and why data pooling is failing."

## Scope

Checked: `fecti.cf.lcamaral.com`, `fecti.d.lcamaral.com`, the container logs of
`fecti-votes` (dockermaster), `fecti-votes-2` (dockerserver-1) and
`fecti-votes-3` (dockerserver-2), and direct timing of
`https://fecti.cecierj.edu.br/mostra/2026` from the Mac and from dockerserver-2.

Not checked: the FECTI server side (no access), traffic from other FECTI users,
and FECTI response times from a network outside the homelab.

## Observations

### O1. The data is stale on both URLs (17:43 UTC)

`GET /votes.json`, `collected_at` and `error` fields:

| URL | Data collected | Age | error |
|---|---|---|---|
| `fecti.cf.lcamaral.com` | 2026-12-16 15:37:52 UTC | 7535 s (2 h 6 min) | `TimeoutError: The read operation timed out` |
| `fecti.d.lcamaral.com` | 2026-12-16 08:46:33 UTC | 32214 s (8 h 57 min) | same |

Both answer HTTP 200. The page shows the old data with the warning banner.
Each request goes to one of the three app copies. Each copy has its own
data, so the age depends on the copy that answers.

### O2. The category page takes more than 20 s, and the app gives up at 20 s

`curl` with `-w` timings, user agent `fecti-votes-diag`:

| From | Time (UTC) | Page | Time to first byte | Total |
|---|---|---|---|---|
| Mac | 17:44 | `categoria/15` | 22.22 s | 22.37 s |
| Mac | 17:44 | `trabalho/3440` | 2.07 s | 2.07 s |
| Mac | 17:44 | `trabalho/3460` | 1.25 s | 1.26 s |
| Mac | 17:44 | `trabalho/3192` | 1.51 s | 1.51 s |
| dockerserver-2 | 17:44 | `categoria/15` | 20.57 s | 20.72 s |
| dockerserver-2 | 17:44 | `trabalho/3440` / `3460` / `3192` | 2.04 / 1.23 / 1.90 s | same |
| Mac | 17:45:09 | `categoria/15` | 20.94 s | 21.12 s |
| Mac | 17:45:40 | `categoria/15` | 20.56 s | 20.72 s |
| Mac | 17:46:11 | `categoria/15` | 21.05 s | 21.21 s |

DNS, TCP and TLS together take less than 0.4 s (one DNS lookup took
0.68 s). The wait is the server's time to build the page. The page is
38601 bytes with 28 projects and no pagination. FECTI returns
`Server: Apache/2.4.41 (Ubuntu)` and `Cache-Control: no-store`.

The app code (`terraform/portainer/stacks/fecti-votes/app.py`, `get()`):
`urllib.request.urlopen(req, timeout=20)`. The socket timeout is 20 s, so a
first byte after 20 s raises `TimeoutError: The read operation timed out`.
`scrape()` fetches the category page first. If that fails, the whole scrape
fails.

### O3. Scrape time grew steadily over 4 days

Successful scrape durations from the container logs, grouped in 6-hour
blocks. Rows are from dockerserver-2. dockermaster shows the same trend.

| Block (UTC) | Scrapes | min | median | max |
|---|---|---|---|---|
| 2026-12-12 18h | 113 | 13.8 s | 14.7 s | 16.6 s |
| 2026-12-13 06h | 298 | 16.6 s | 17.1 s | 20.9 s |
| 2026-12-13 18h | 354 | 22.7 s | 23.9 s | 44.5 s |
| 2026-12-14 06h | 103 | 23.9 s | 24.5 s | 26.1 s |
| 2026-12-15 06h | 16 | 25.3 s | 26.3 s | 28.8 s |
| 2026-12-16 12h | 9 | 25.4 s | 26.6 s | 27.0 s |

The fastest scrape went from 13.8 s to about 25.4 s. Since 2026-12-14 the
number of good scrapes per block drops sharply.

### O4. Failures start when the category page crosses 20 s

Hourly counts of `scraped` / `scrape failed` log lines:

- dockerserver-2: no failures until 2026-12-13 16h. Failures grow through
  2026-12-15. On 2026-12-15 13h–23h nearly every hour has only failures.
  On 2026-12-16 00h: 54 failures and 0 successes.
- dockermaster: last success 2026-12-16 08:46:33. Failures at 14:37, 15:24,
  17:43.
- dockerserver-1: last success 2026-12-16 09:48:44.

A success now happens only when the category page answers in less than 20 s.

### O5. A failed scrape is retried on the next request, with no back-off

In `Cache.get()`, data older than `CACHE_SECONDS` (30 s) starts a new
scrape on the next request. A failure does not update `collected_at`, so
after a failure every next request starts another scrape. On 2026-12-16 00h
dockerserver-2 logged 54 failed scrapes in one hour.

### O6. `/live/3440` broken pipes (side issue)

`BrokenPipeError` counts in the logs: dockermaster 82, dockerserver-1 200,
dockerserver-2 1492 (1483 of them at `app.py` line 337, the `/live` reply).
The client closed the connection before the reply was sent. `Live.get()`
holds one lock during the FECTI request (about 1–2 s per call), so
`/live` calls queue behind each other. The page polls `/live` every 10 s and
reloads every 30 s. Requests still pending at reload time are dropped.
This does not affect the scrape.

## Root cause

FECTI's category page (`/mostra/2026/categoria/15`) now takes 20.6–22.4 s to
start its reply. The app's fixed 20 s socket timeout is shorter than that.
So the first step of every scrape fails, and the app keeps serving the last
good data. [O2, O4]

The project pages are still fast (1.2–2.1 s). Only the category page is slow.
[O2]

## Contributing factors

- All-or-nothing scrape: the category page is fetched on every refresh,
  although its project list does not change. [O2]
- No back-off after a failure: each request after a failure starts a new
  20 s attempt against the slow page. [O5]
- Three independent app copies scrape on their own, which triples the load on
  FECTI. [O1, earlier evidence `2026-12-12-fecti-votes-page.md`]

## Hypotheses (not verified)

- H1. The category page time grows with the number of votes (for example a
  per-request count over a growing votes table). It fits O3: the page size
  stayed at 38601 bytes while the time grew. No access to FECTI to confirm.
- H2. Our own polling adds to FECTI's load. It cannot be measured from here,
  because FECTI's other traffic is unknown.

## Unknowns

- Whether FECTI is equally slow from outside the homelab network.
- Whether the slowness will keep growing.

## Fix, local test (2026-12-16 19:04–19:13 UTC, Mac, not the homelab)

Changes in `terraform/portainer/stacks/fecti-votes/app.py`:

- The category page is read only every `LIST_SECONDS` (900), with
  `LIST_TIMEOUT` 90 s. If it fails, the last list is kept.
- Each refresh reads only the project pages (`PAGE_TIMEOUT` 20 s).
  A project page that fails keeps its last count.
- After a failed refresh: wait 30, 60, 120 s, at most `BACKOFF_MAX` 300 s.
- `/live`: one FECTI read at a time. Other callers get the last value.
- `_send` ignores `BrokenPipeError` and `ConnectionResetError`.

### Against the real FECTI (GET only, never `/votar/`)

Python 3.14 on the Mac, `PORT=8099`, default settings.

| Time (UTC) | Log line |
|---|---|
| 19:05:04 | `category page: 28 projects in 21.7s` |
| 19:05:10 | `scraped 28 projects in 27.5s` (first load, first GET 200 in 24.6 s) |
| 19:05:52 | `scraped 28 projects in 5.5s` |
| 19:06:36 | `scraped 28 projects in 5.5s` |
| 19:07:20 | `scraped 28 projects in 5.6s` |

The old code fails on the 21.7 s category page. `/votes.json` after each
refresh: age 6 s, `error: null`, 28 projects. Ten parallel `/live/3440` calls
with an empty cache all returned 200 in 2.09 s, so they shared one read.

### Against a fake FECTI (`/tmp/fecti-test/fake.py`, no real vote)

Settings: `CACHE_SECONDS=5 LIST_SECONDS=15 LIST_TIMEOUT=6 PAGE_TIMEOUT=2`.

| Test | Result |
|---|---|
| Category page 4 s (more than `PAGE_TIMEOUT`, less than `LIST_TIMEOUT`) | Loads. Category read twice in 25 s, project pages on each refresh |
| Category page HTTP 500 after `LIST_SECONDS` | List kept, votes still update, warning shown |
| One project page HTTP 500 | That count kept, the others update, warning `1 projeto(s) sem leitura nova` |
| All pages HTTP 500, one request every 2 s for 100 s | 3 attempts only (log: next try in 30 s, 60 s, 120 s), old data served |
| `/live` with a cached value, 10 parallel calls after it expired | 1 call 1.51 s (the read), 9 calls under 1 ms with the last value |
| Client gives up after 0.3 s on `/live` (3 times) | 0 tracebacks in the log |
| Cold start while FECTI returns 500 | 503 at once, no retry within 30 s. After FECTI was back, 200 |

Not tested locally: the Compose deploy and the rproxy path. They are unchanged.
