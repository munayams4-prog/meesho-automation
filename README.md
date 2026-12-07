# Meesho Automation — GitHub Actions + Playwright + Telegram

This repository runs in GitHub Actions; Python does **not** need to be installed on your phone.

## Important limits and safety

- Meesho's Seller Panel is a private, changing website, not a documented public automation API. This package cannot safely guess the account's Pending/Ready-to-Ship URLs or selectors. You must verify them against your own panel before enabling order-changing actions.
- `ENABLE_ORDER_ACTIONS` defaults to `false`. With it false, the workflow only checks whether the saved session can open Meesho and sends a Telegram status. It will not accept orders or download labels.
- Do not enable order actions until all URLs/selectors have been verified and tested. A wrong selector can act on the wrong control.
- This automation does not bypass CAPTCHA, OTP, or security checks. If Meesho asks for verification, it stops and alerts you.
- Never share your Cookie-Editor JSON or Telegram bot token in chat, screenshots, issues, or source files. Store them only as GitHub Actions Secrets.
- Follow Meesho's seller terms and use automation only where permitted.

## Files

```text
.github/workflows/meesho-orders.yml
meesho_bot.py
requirements.txt
README.md
```

## 1. Upload to a Private GitHub repository

Extract the ZIP and upload the **contents** to the repository root, preserving the `.github/workflows/` folder. The workflow must be at `.github/workflows/meesho-orders.yml` on the default branch (usually `main`).

On Android, some file managers hide dot-folders. If `.github` is hidden, use GitHub's **Add file → Create new file** and create `.github/workflows/meesho-orders.yml`; then paste the workflow YAML from this ZIP. Upload the other three files to the repository root.

## 2. Add GitHub Actions Secrets

Repository → Settings → Secrets and variables → Actions → New repository secret:

| Secret name | Value |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token from BotFather. Keep private. |
| `TELEGRAM_CHAT_ID` | Your Telegram numeric user/chat ID. Start your bot with `/start` first. |
| `MEESHO_COOKIE_JSON` | Full Cookie-Editor JSON export for `supplier.meesho.com` / `meesho.com`. |

Use the exact secret name `MEESHO_COOKIE_JSON` (not `MEESHO_COOKIES` or `MEESHO_COOKIE`).

## 3. First test — session check only

Do not create any repository variables yet. `ENABLE_ORDER_ACTIONS` is blank/false by default. Go to Actions → Meesho order automation → Run workflow. A successful run should send a Telegram message saying the session check passed and order-changing actions are disabled.

If it reports an expired session, export fresh cookies after signing in normally. Do not try to bypass OTP/CAPTCHA.

## 4. Configure order pages and selectors before enabling

The following **Repository Variables** are required for order processing. They are intentionally not guessed here:

| Variable | What it must contain |
|---|---|
| `MEESHO_PENDING_URL` | Exact Pending Orders page URL copied from your logged-in Seller Panel |
| `MEESHO_READY_URL` | Exact Ready to Ship page URL copied from your logged-in Seller Panel |
| `PENDING_ORDER_ROW_SELECTOR` | CSS selector matching one row/card per pending order |
| `PENDING_SELECT_ALL_SELECTOR` | CSS selector matching exactly one Pending page Select All control |
| `ACCEPT_BUTTON_SELECTOR` | CSS selector matching exactly one action that moves selected orders forward |
| `CONFIRM_BUTTON_SELECTOR` | CSS selector matching exactly one confirmation control in the popup |
| `READY_SELECT_ALL_SELECTOR` | CSS selector matching exactly one Ready to Ship Select All control |
| `DOWNLOAD_LABELS_BUTTON_SELECTOR` | CSS selector matching exactly one Download Labels control |

Add them under Repository → Settings → Secrets and variables → Actions → Variables → New repository variable.

**Do not guess selectors.** If you cannot identify them, leave `ENABLE_ORDER_ACTIONS` false and ask for help using screenshots with all customer/personal data and cookies hidden. The current script fails closed if a required selector is missing or matches more than one element.

## 5. Enable order processing only after verification

After every URL and selector has been verified against the current Seller Panel UI, add repository variable:

`ENABLE_ORDER_ACTIONS` = `true`

This enables selecting pending orders, accepting/confirming them, then selecting Ready to Ship orders and downloading labels. Check the first successful run manually before relying on the schedule.

## 6. Schedule

- 12:00 AM India time = 18:30 UTC (GitHub cron: `30 18 * * *`)
- 11:40 AM India time = 06:10 UTC (GitHub cron: `10 6 * * *`)

GitHub scheduled workflows can start late during high load and may be disabled for inactive public repositories; this repository should remain private. Manual runs are available via `workflow_dispatch`.

## Cookie-Editor export notes

1. Sign in to Meesho normally in a browser.
2. Open Cookie-Editor on the Meesho Seller Panel domain.
3. Export the cookies as JSON (not a `Cookie: name=value` header string).
4. Copy the entire JSON privately into the GitHub Secret `MEESHO_COOKIE_JSON`.
5. Do not paste cookies into ChatGPT, Telegram, README, or repository files.

The cookie parser accepts a Cookie-Editor array or an object containing a `cookies` array, normalizes domain/path or URL cookie forms, and ignores unrelated domains. It cannot guarantee that a session remains valid; sessions can expire or require fresh verification.

## Troubleshooting

- `Cookie should have either url or path`: replace the old `meesho_bot.py` with this ZIP's version; it normalizes host-only and domain cookies and adds them individually.
- `session expired`: export fresh cookies after normal sign-in.
- `selector is not configured`: order processing is not ready; configure and verify the corresponding repository variable.
- `expected one matching element`: the selector is too broad or no longer matches the current UI; keep order actions disabled until corrected.
- Telegram alert missing: verify bot token/chat ID secrets and send `/start` to your bot.

No secrets are required in source code. Never commit real cookie JSON, bot tokens, or chat credentials.
