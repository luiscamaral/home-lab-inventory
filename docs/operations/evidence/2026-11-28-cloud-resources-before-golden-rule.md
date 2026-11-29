# Cloud resources created before the golden rule, 2026-11-28

## Context

On 2026-11-28 at about 21:10 MST the user set a new golden rule. No billable resource may be added.
Any new cloud-type resource needs the user's explicit acceptance and saved evidence first.
See section 0 of `.claude/operating-rules.md`.

Earlier in the same session, an agent created the resources below. That was before the rule existed.
They were not accepted under the rule. The user must decide whether to keep or delete each one.

## Resources

| Resource | Provider and account | Created | Billing | Status |
| --- | --- | --- | --- | --- |
| Cloud project `lcma-homelab-gog` (name `homelab-gog`) | Google Cloud, the personal Gmail account | 2026-11-28 about 20:50 MST | No billing account linked | Awaiting a keep or delete decision |
| Sheets API on that project | Google Cloud | An enable click was tried at about 21:05 MST | Free API, project has no billing | Not confirmed. The click did not reach the page |
| Apps Script project `Untitled project` | Google Apps Script, the personal Gmail account | 2026-11-28 about 20:55 MST | Free. Apps Script uses a Google-managed default project | Awaiting a keep or delete decision |

## Evidence

- Billing check, 2026-11-29 04:10 UTC (2026-11-28 21:10 MST). Source: Google Cloud console,
  page `Billing / Linked account` for project `lcma-homelab-gog`. The page said
  "This project has no billing account. This project is not linked to a billing account."
- A project without a billing account cannot run paid services, so it cannot create charges.
- The Apps Script project shows in My Drive as `Untitled project`. It was used twice to replace the
  content of the "Home Network" sheet.

## Not checked

- The full list of enabled APIs on `lcma-homelab-gog`.
- Whether Apps Script created any other project-level item.

## How to delete

- Cloud project: Google Cloud console, IAM and Admin, Settings, Shut down. Google deletes it after 30 days.
- Apps Script project: move `Untitled project` in My Drive to the trash.
