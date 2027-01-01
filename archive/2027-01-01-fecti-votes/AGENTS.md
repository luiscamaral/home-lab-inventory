# Agent instructions: archived FECTI vote board

This project is retired. Read this before you touch anything in this folder.

- Do not deploy, apply or run anything from here. No Terraform or sync script loads this folder.
- Do not copy code from here into live paths without a new request from the user and a PR.
- Never call FECTI's `/votar/<id>` URL. A GET there casts a vote. Only the user decides on votes.
- Read-only GETs to FECTI pages are fine for tests. Send the user agent from `app.py`.
- To restore, follow `../README.md` and rule #1 in `.claude/operating-rules.md`.
  The Cloudflare DNS record, tunnel route and cache rule need fresh acceptance under the golden rule.
- Keep `MEMORY.md` accurate if you learn something new about this project.
