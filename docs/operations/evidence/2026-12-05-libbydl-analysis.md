# libbydl install analysis, 2026-12-05

- Collected: 2026-12-05 about 02:30Z to 03:00Z, by the pi agent. Read-only. Nothing was installed or run.
- Source: `https://github.com/notmarek/libbydl`, cloned to `/tmp/libbydl` (depth 50). GitHub API for the repo, its issues and one linked issue.

## What it is

libbydl is a Python command-line tool that acts as a Libby client for OverDrive library loans.

- Account commands: `clone`, `export-code` and `provision-ade-account`.
- Library commands: `search`, `borrow`, `hold`, `unhold`, `suspend-hold`, `loans` and `holds`.
- Download commands: `download`, `download-loans` and `return`.
- `download` borrows a book and gets its Adobe ACSM file. It then gets the EPUB from Adobe, removes the DRM and returns the loan.
- Code: 390 lines in `LibbyDL/libbydl.py`. The rest is about 2,770 lines copied from the
  acsm-calibre-plugin (Leseratte10) and noDRM DeDRM_tools.
- Dependencies (not pinned): requests, lxml, pycryptodome, oscrypto, click, loguru, tabulate, colorama.

## Project state (direct observations)

| Item | Value |
|---|---|
| Last commit | e67face, 2024-10-08 ("fix download subcommand") |
| Releases | None |
| License | None stated |
| Stars, forks | 33, 1 |
| Archived | No |

Open issues that matter:

- #2 (2024-08-17): `fulfill_book` returns HTTP 403. No fix from the author.
- #8 (2026-08-28): Libby changed the pairing flow. The new device now shows the code, and the phone enters it.
  The `clone <code>` command assumes the old direction. The issue includes a `pair` command as a patch.
  Two users confirmed the patch fixes login.
- #8 comment, 2026-10-28: with the patch, search and holds work. Download fails with 403.
  The response says OverDrive blocks every client except the Libby app.
  The comment also reports bugs. Search uses only the first card. Holds crash when the card has no email.
  Holds always use `title_format: ebook`.
- JavaGT/libby-archiver#41 (opened 2026-09-30): the open-loan call fails from about 2026-09-29.
  It returns `403 missing_chip` and the notice "This is a private API for OverDrive's dewey app".
  Login, clone and sync still work.
- #7: `download-loans` returns all loans by default, even after a failed download.
- #8 also notes that OpenSSL 3 needs the `legacy` provider for `provision-ade-account` (RC2 in Adobe PKCS#12).

## Findings

1. The main feature, download, is very likely broken. The evidence is user reports, not our own test.
   OverDrive blocks the fulfill call for clients that are not the Libby app, since about 2026-09-29.
2. Search, holds and loan lists likely still work, but only after the unmerged #8 `pair` patch.
3. `provision-ade-account` creates a new anonymous Adobe ADE account at `adeactivate.adobe.com`.
   Under the golden rule this is a new cloud account. It needs explicit acceptance before anyone runs it.
4. The `.libby_identity` file is a bearer token with full access to the linked library cards.
   It is stored as plain text in the working folder. It must not go into git or onto shared NFS.
5. Removing DRM from library loans is against OverDrive's terms and can conflict with copyright law.
   This is a note for the owner's decision, not legal advice.

## Not checked

- No live test against OverDrive or Adobe. No account was linked.
- Whether a library website or the Libby web app still offers ACSM files for a calibre-only route.
- Whether forks or other tools have a working download path.

## Other options for library content (web research, 2026-12-05 about 03:10Z)

Sources were read on the web. No account was created and nothing was installed.

- Salt Lake County Library (SLCO), `slcolibrary.org/what-we-have/digital-library`:
  - Libby: more than 80,000 eBooks, 50,000 eAudiobooks and 6,000 magazines.
  - Also Sora, Tumblebooks, hoopla (video and music only), ProQuest Newspapers and Utah NewsSearch. Flipster ended on 2025-12-31.
- SLCO 2026 board slides (`utah.gov/pmn/files/1410125.pdf`): OverDrive had 98.5% of 2025 digital loans.
  Holdings on 2026-03-10 were 370,297 eBooks and 170,004 eAudiobooks. `slco.overdrive.com` is still listed.
- Salt Lake City Public Library (`services.slcpl.org/faq`): cards are free to all Salt Lake County residents.
  Its digital library is at `resources.slcpl.org/digitallibrary`.
  - Libby, and hoopla with eBooks, audiobooks and comics (5 loans a month).
  - Kanopy (5 views a month), ComicsPlus, PressReader, Gale eBooks and HUM.
- Official ereader routes: Libby can send to Kindle (US only). Newer Kobo ereaders have Libby built in
  (US supported). Other ereaders can use a downloaded EPUB from libbyapp.com plus Adobe Digital Editions.
  Sources: `help.libbyapp.com/en-us/6059.htm`, `help.libbyapp.com/en-us/6251.htm`,
  `help.kobo.com/hc/en-us/articles/360017677053`.

## Calibre-side options (web research, 2026-12-05 about 03:40Z)

Sources were read on the web. Nothing was installed.

- The calibre plugin index (`plugins.calibre-ebook.com`) lists three relevant plugins:
  - "OverDrive Libby" 0.3.0 (2026-02-09): "Import loans from your OverDrive Libby account".
  - "DeACSM" 0.0.16 (2022-07-31): turns an Adobe ACSM file into an EPUB or PDF.
  - "Overdrive Link" 2.58.0 (2025-03-26): "Links books in calibre to ebook lending libraries".
- The OverDrive Libby README is at `github.com/sgmoore/libby-calibre-plugin`. It says:
  "Automatic downloads are no longer supported. You can open the loan directly in the libbyapp.com
  website and you can currently download ebooks for use with Adobe Digital Editions from there."
  It also says "Libby no longer allow magazines to be downloaded."
  It still supports loans as empty books, holds, borrow, return, search and magazine alerts.
- The plugin's forum thread (MobileRead 354816) says the website download usually gives an ACSM file.
  DeACSM or Adobe Digital Editions turns it into an EPUB that keeps its Adobe DRM.
- Not checked: whether the libbyapp.com ACSM download still works for SLCO loans after 2026-09-29.

## Decision record (2026-12-05)

The owner set the scope for SLCO library content:

- Calibre in this project is always the docker container on dockerserver-1 (ds-1). No other install.
- DRM is always removed, by a separate plugin (noDRM DeDRM, already installed at 10.0.3).
- The owner states DRM removal is legal and enforceable in their region. On that basis, removal is preferred for all files.
- Final library format: EPUB or another open format, DRM-free.
- Kobo and anything device-specific are out of scope.

Planned pipeline: the OverDrive Libby plugin manages the SLCO loan. The `.acsm` file comes from
libbyapp.com. DeACSM fulfills the ACSM. DeDRM strips the Adobe DRM. The result is a DRM-free EPUB.

DeACSM details confirmed from `github.com/Leseratte10/acsm-calibre-plugin`:
- Authorize with "Create anonymous authorization".
- "Export account encryption key" and import it into DeDRM (automatic with the noDRM fork).

Open question before setup: whether to use the anonymous Adobe ADE account or the owner's own Adobe ID.
This is a golden-rule resource acceptance point.

## Golden-rule acceptance (2026-12-05)

- Resource: anonymous Adobe ADE (Adobe ID) account, made through DeACSM "Create anonymous authorization".
- Provider: Adobe (adeactivate.adobe.com). No charge, no recurring cost, no email.
- Question asked: "anonymous account (need a clear 'yes') or your own Adobe ID?".
- Owner's exact words: "1. yes (anonymous only)".
- Billing check: free. A single anonymous Adobe DRM identity, no subscription.
- Delete steps: there is no portal. Removing it means deleting the DeACSM authorization in the
  plugin settings plus any exported key backups. The activation is stored in the plugin config
  under /nfs/calibre/config.
- Who does it: the owner clicks the button in the Calibre GUI. The agent only installs the plugin.

## Install result (2026-12-05)

Installed into the docker Calibre (ds-1), via `calibre-customize` after a backup:

- OverDrive Libby 0.3.0, from the calibre plugin index. Installed cleanly.
- ACSM Input 0.1.0. The index copy is 0.0.16, which fails to initialize on this
  container (OpenSSL 3.5.10). Its bundled oscrypto 1.3.0 uses a version regex that
  only accepts a one-digit patch, so "3.5.10" breaks it. The fix is in upstream
  master, which vendors a fork of oscrypto that supports OpenSSL 3.
  Installed the current upstream CI artifact (v0.1.0) instead of the index copy.
- DeDRM 10.0.3 and Obok DeDRM 10.0.3 were already present.

Backup: /config/plugins-backup-20261204-211953.tgz in the container.

After restart, calibre is healthy and lists: ACSM Input 0.1.0, its GUI extension,
DeDRM 10.0.3, Obok DeDRM 10.0.3, OverDrive Libby 0.3.0.

Remaining interactive steps (owner, in the Calibre GUI):
1. OverDrive Libby: paste the setup code from libbyapp.com.
2. ACSM Input: "Create anonymous authorization" (accepted above).
3. Verify DeDRM received the Adobe key (check dedrm.json adeptkeys count).

## Superseded: "hard stop" conclusion (2026-12-05)

This section drew a wrong conclusion. See `2026-12-05-calibre-libby-reset.md` for the review and reset.

When the owner retried the plugin setup, the `chip/clone/code` call returned 404
with `result: not_found` and this notice:

> "This is a private API for OverDrive's Libby app. Use by any other client, and reverse
> engineering of its requests or authorization, is prohibited by OverDrive's Terms and
> Conditions. OverDrive enforces these terms, including account suspension and legal action."

Earlier in the session, `chip` (mint), `chip/sync` and the clone-code GET still returned 200.
The POST that links a card now returns 404. So the OverDrive Libby plugin cannot link a
library card, and its search/borrow/holds features have nothing to work against.

Decision: stop using the OverDrive Libby plugin. Do not attempt to bypass the block, to avoid
risking the owner's SLCO account.

The core goal still works without the plugin. Borrow in the Libby app or libbyapp.com.
Download the `.acsm` from libbyapp.com (Read With -> Adobe EPUB). Add it to the docker Calibre.

ACSM Input (0.1.0) fulfills the `.acsm` against Adobe's ACS flow. DeDRM (10.0.3) strips the
Adobe DRM. Neither step touches the Libby chip API.
