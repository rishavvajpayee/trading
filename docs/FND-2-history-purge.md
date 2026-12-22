# FND-2: purge binance/.env from git history

Status: prepared only. No history was rewritten and nothing was pushed. Secret values are never recorded here.

## Findings so far
- `git log --oneline -- binance/.env` on the current clone lists 5 commits that touched the file (ce9d3c9, 3024d7a, 039822e, 0e3b62f, dc4cea3, 8949b12).
- Branches on origin: development, hotfix-master, master, pnlbug, foundry/wip/j_272cb366 (plus foundry/wip/j_2aeaa7b1).
- `.gitignore` now contains `.env` and `binance/.env`.

## Owner steps (require approval before any force-push)
1. `git clone --mirror <origin> trading.git` and keep an untouched backup copy.
2. `pip install git-filter-repo`, then in the working mirror: `git filter-repo --invert-paths --path binance/.env`.
3. Verify: `git log --all --oneline -- binance/.env` prints nothing.
4. Scan the backup mirror for Binance keys / Gmail app passwords (`git grep -E` over `git rev-list --all`); record only file, short SHA and kind.
5. Owner approval of the branch list, then: `git remote add origin <url>` and `git push --force origin 'refs/heads/*:refs/heads/*'`.
6. Confirm `binance/.env` is absent on every branch. Open job branches (foundry/fnd-1-..., foundry/wip/*) will diverge and need rebasing.
7. Rotate the Binance API key/secret and revoke any Gmail app password; record confirmation below.

## Approval
Pending.

## Rotation
Pending.

## Scan (history scan report, values redacted)

Method: `git grep -E` over every commit from `git rev-list --all` for 64-character alphanumerics (Binance API key/secret shape) and for 16-letter lowercase strings near password/Admin_email/smtp (Gmail app password shape). Only file, short commit and kind are recorded; every secret value is redacted.

| File | Commits (first / count) | Kind | Verdict |
|---|---|---|---|
| binance/.env | 0e3b62f (first), 25 commits matched | Binance API key/secret | confirmed leak, redacted |
| binance/.env | 21 commits matched, e.g. 07ab976 | Gmail app password | likely leak, redacted; revoke |
| binance/trade_app/taapi.py | 390fe3f (first), 5 commits | 64-char token (third-party API) | review, redacted |
| binance/trade_folder/taapi.py | 390fe3f | 64-char token (third-party API) | review, redacted |
| binance/trade_app/machine_learning/ml_api.py | 039822e (first), 108 commits | 64-char string | review, redacted |

All hits except those in binance/.env need manual owner review. Rotate all of the above regardless.
