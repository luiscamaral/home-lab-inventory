# Libby store for the Salt Lake County Library

A calibre store plugin for the Docker Calibre on dockerserver-1 (ds-1).

It adds **Libby - Salt Lake County Library** to calibre's **Get books**.
It opens the official Libby web app (`https://libbyapp.com/library/slco`) in calibre's built-in store browser.
There you can browse, search, borrow and download loans without leaving calibre.

The plugin calls no Libby or OverDrive API. It only opens the public web app.
The OverDrive Libby plugin used a private API, and it no longer links (see the evidence below).

## How a loan becomes a DRM-free EPUB

1. **Get books** opens Libby. You sign in once with your SLCO card. The store browser keeps the login.
2. You borrow a book, then pick **Read With**, then the EPUB/Adobe download. Libby gives an `.acsm` file.
3. Calibre adds the `.acsm` to the library. If it asks where to save the file, save it in `/upload/libby-inbox`.
   Auto-add watches that folder.
4. The **ACSM Input** plugin downloads the book. The **DeDRM** plugin removes the DRM.
   The result is an EPUB.

Typing a title in the Get books search box gives one result. That result opens Libby's own search page for the title.

## Build and install

```bash
./build.sh   # writes dist/libby-slco-store.zip
```

Install from a clean checkout of `main`, after a backup of the calibre plugins folder:

```bash
scp dist/libby-slco-store.zip dockerserver-1:/tmp/
ssh dockerserver-1 'docker cp /tmp/libby-slco-store.zip calibre:/tmp/ && \
  docker exec calibre chown abc /tmp/libby-slco-store.zip && \
  docker exec -u abc -e HOME=/config calibre /opt/calibre/calibre-customize -a /tmp/libby-slco-store.zip'
ssh dockerserver-1 'docker restart calibre'
```

Remove with `calibre-customize -r "Libby - Salt Lake County Library"`.

## Related setup (not in this plugin)

| Item | State |
|---|---|
| ACSM Input | 0.1.0, built from the upstream `bytebooks` branch (`bcded7c`). Anonymous authorization. |
| DeDRM | 10.0.3 (noDRM), with the ACSM Input key imported. |
| Auto-add folder | `/upload/libby-inbox`, set in calibre preferences under Adding books. |

## Evidence

- `docs/operations/evidence/2026-12-05-libbydl-analysis.md`
- `docs/operations/evidence/2026-12-05-calibre-libby-reset.md`
