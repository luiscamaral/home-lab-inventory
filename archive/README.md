# Archive

This folder keeps retired projects. Nothing here is deployed, and no tool in
this repo reads it. Terraform, the sync scripts and CI ignore it.

## Rules

- One folder per project, named `YYYY-MM-DD-<project>` by retirement date.
- Move the project's files here with `git mv`, so the history follows them.
- Keep the original paths under `source/`. Then a restore is a plain move back.
- Store removed blocks from shared files, such as a Terraform resource or a DNS line,
  as `.txt` files under `source/`, next to their original path.
- Never store secrets here. Secrets stay in Vault or the Keychain.
- Tag the last `main` commit that had the project live as `archive/<project>`.

## Each project folder has

| File | What it holds |
| --- | --- |
| `README.md` | What it was, when it ran, what was removed, and how to restore it |
| `AGENTS.md` | Instructions for AI agents that read the folder |
| `MEMORY.md` | Decisions, lessons and user preferences from the AI sessions |
| `source/` | The retired files, at their original paths |
| `evidence/` | Evidence files that only concern this project |

## Restore a project

1. Read its `README.md` and `AGENTS.md`.
2. Follow rule #1 in `.claude/operating-rules.md`: branch, PR, merge, then apply from `main`.
3. Move the files back from `source/`, re-add the `.txt` blocks, and run a plan first.
4. Any new cloud resource needs fresh acceptance under the golden rule in `AGENTS.md`.

## Index

| Folder | Retired | What it was |
| --- | --- | --- |
| [2027-01-01-fecti-votes](2027-01-01-fecti-votes/README.md) | 2027-01-01 | FECTI 2026 vote board at `fecti.cf.lcamaral.com` |
