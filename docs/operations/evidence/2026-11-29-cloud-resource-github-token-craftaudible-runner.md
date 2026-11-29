# Cloud resource reported after the golden rule: GitHub token of the CraftAudible runner

Recorded 2026-11-29 by the CI/CD agent of CraftAudible (`ca-cicd`), under section 0 of
`.claude/operating-rules.md` ("If you find a resource that was created without acceptance").

## The resource

| Field | Value |
| --- | --- |
| Resource | Fine-grained personal access token `craftaudible-lab-runner` |
| Provider and account | GitHub, user `luiscamaral`, resource owner `tbiot2` |
| Scope | Repository `tbiot2/CraftAudible` only. Permissions: Administration read and write, Metadata read |
| Expiry | None (chosen in the browser form) |
| Created | 2026-11-28 about 20:20 MST, in the user's Firefox, after the user's passkey confirmation |
| Stored | Vault `secret/homelab/github-runner-craftaudible` (`github_token`) |
| Used by | Stack `github-runner-craftaudible` on dockerserver-1 (PR #214) |
| Billing | Free. A token has no cost |

It was made about 50 minutes before the golden rule was recorded (2026-11-28 about 21:10 MST), on the
user's instruction ("Please do it yourself using your skills").

## The user's decision (2026-11-28, about 21:25 MST)

The agent asked: "Under the golden rule I must report one item: the fine-grained GitHub token
`craftaudible-lab-runner` ... Keep it?" The user's exact answer:

> Keep it

## How to delete

GitHub > Settings > Developer settings > Fine-grained tokens > `craftaudible-lab-runner` > Delete. The LAB
runner then stops; remove its stack (`portainer_stack.github_runner_craftaudible`) and the Vault secret.
