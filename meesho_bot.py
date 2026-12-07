"""Meesho Seller Panel helper for GitHub Actions.

This project intentionally fails closed. Meesho's seller UI is not a public,
stable automation API; selectors and page URLs must be verified for the account.
No CAPTCHA/OTP/security challenge is bypassed. Order-changing actions stay
DISABLED until the owner explicitly enables them after testing selectors.
"""
from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from playwright.sync_api import sync_playwright

BASE_URL = os.getenv("MEESHO_BASE_URL", "https://supplier.meesho.com").rstrip("/")
PENDING_URL = os.getenv("MEESHO_PENDING_URL", "").strip()
READY_URL = os.getenv("MEESHO_READY_URL", "").strip()
ARTIFACTS = Path("artifacts")
DOWNLOADS = ARTIFACTS / "labels"
ARTIFACTS.mkdir(exist_ok=True)
DOWNLOADS.mkdir(parents=True, exist_ok=True)


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def required(name: str) -> str:
    value = env(name)
    if not value:
        raise RuntimeError(f"Missing required GitHub Secret: {name}")
    return value


def telegram(method: str, data: dict[str, Any] | None = None,
             files: dict[str, Any] | None = None) -> dict[str, Any]:
    token = required("TELEGRAM_BOT_TOKEN")
    chat_id = required("TELEGRAM_CHAT_ID")
    payload = dict(data or {})
    payload["chat_id"] = chat_id
    response = requests.post(
        f"https://api.telegram.org/bot{token}/{method}",
        data=payload, files=files, timeout=90,
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        # Do not include request data or credentials in the error.
        raise RuntimeError(f"Telegram {method} request was rejected")
    return result


def send_message(message: str) -> None:
    telegram("sendMessage", {"text": message[:4000]})


def send_document(path: Path, caption: str) -> None:
    with path.open("rb") as handle:
        telegram("sendDocument", {"caption": caption[:900]},
                 {"document": (path.name, handle, "application/pdf")})


def send_failure_screenshot() -> None:
    shot = ARTIFACTS / "failure.png"
    if shot.exists():
        try:
            with shot.open("rb") as handle:
                telegram("sendPhoto", {"caption": "Meesho automation failure screenshot"},
                         {"photo": (shot.name, handle, "image/png")})
        except Exception:
            pass


def normalize_cookie(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize Cookie-Editor and Playwright cookie objects safely.

    Cookie-Editor commonly exports domain/path/name/value. Playwright requires
    either url OR both domain and path. This function always supplies one valid
    form and rejects cookies outside meesho.com.
    """
    name, value = raw.get("name"), raw.get("value")
    if not isinstance(name, str) or not name or value is None:
        return None

    original_domain = str(raw.get("domain") or "").strip().lower()
    leading_dot = original_domain.startswith(".")
    domain = original_domain.lstrip(".")
    if domain and not (domain == "meesho.com" or domain.endswith(".meesho.com")):
        return None

    item: dict[str, Any] = {
        "name": name,
        "value": str(value),
        "secure": bool(raw.get("secure", True)),
        "httpOnly": bool(raw.get("httpOnly", False)),
    }

    path = raw.get("path")
    path = path if isinstance(path, str) and path.startswith("/") else "/"
    host_only = raw.get("hostOnly")
    if domain and (host_only is False or leading_dot):
        # Domain cookie: Playwright needs BOTH domain and path.
        item["domain"] = "." + domain
        item["path"] = path
    else:
        # Host-only cookie, or an export without a usable domain: use URL form.
        host = domain or "supplier.meesho.com"
        item["url"] = f"https://{host}{path}"

    expiry = raw.get("expirationDate", raw.get("expires"))
    if expiry not in (None, "", 0, -1, "-1"):
        try:
            expiry_num = float(expiry)
            if expiry_num > 0:
                item["expires"] = expiry_num
        except (TypeError, ValueError):
            pass

    same_site = str(raw.get("sameSite", "Lax")).strip().lower()
    item["sameSite"] = {
        "strict": "Strict", "no_restriction": "None", "none": "None",
        "lax": "Lax", "unspecified": "Lax", "": "Lax",
    }.get(same_site, "Lax")
    if item["sameSite"] == "None":
        item["secure"] = True
    return item


def load_cookies(context) -> int:
    raw_json = required("MEESHO_COOKIE_JSON")
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise RuntimeError("MEESHO_COOKIE_JSON is not valid JSON. Re-export Cookie-Editor JSON.") from exc

    if isinstance(parsed, dict):
        # Cookie-Editor list, Playwright storageState, or wrapped export.
        parsed = parsed.get("cookies", parsed.get("data", []))
    if not isinstance(parsed, list):
        raise RuntimeError("Cookie JSON must be a list or an object containing a cookies list.")

    normalized = [normalize_cookie(c) for c in parsed if isinstance(c, dict)]
    cookies = [c for c in normalized if c is not None]
    if not cookies:
        raise RuntimeError("No valid meesho.com cookies found in the JSON export.")

    added = 0
    rejected = 0
    for cookie in cookies:
        try:
            # Add individually so one malformed export row cannot hide the cause.
            context.add_cookies([cookie])
            added += 1
        except Exception:
            rejected += 1
    if added == 0:
        raise RuntimeError("Playwright rejected every Meesho cookie. Check Cookie-Editor export format.")
    print(f"Loaded {added} Meesho cookies; ignored {rejected} invalid cookie row(s).")
    return added


def is_login_or_challenge(page) -> bool:
    url = page.url.lower()
    try:
        body = (page.locator("body").inner_text(timeout=10000) or "").lower()
    except Exception:
        body = ""
    markers = ("enter mobile number", "verify otp", "send otp", "login to meesho",
               "captcha", "security verification", "verify your identity")
    return any(x in url for x in ("login", "signin", "sign-in")) or any(x in body for x in markers)


def screenshot(page, name: str = "failure.png") -> None:
    try:
        page.screenshot(path=str(ARTIFACTS / name), full_page=True, timeout=20000)
    except Exception:
        pass


def configured_locator(page, variable: str, description: str):
    selector = env(variable)
    if not selector:
        raise RuntimeError(
            f"{variable} is not configured. Verify the Meesho page and selector first; refusing to guess {description}."
        )
    locator = page.locator(selector)
    count = locator.count()
    if count != 1:
        raise RuntimeError(f"{description}: expected one matching element, found {count}.")
    return locator


def check_meesho_url(value: str, label: str) -> str:
    if not value:
        raise RuntimeError(f"{label} is not configured in GitHub Actions Variables.")
    parsed = urlparse(value)
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith("meesho.com"):
        raise RuntimeError(f"{label} must be an HTTPS URL on meesho.com.")
    return value


def extract_pdfs(download_path: Path, suggested_name: str) -> list[Path]:
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(suggested_name).name)
    target = DOWNLOADS / (safe_name or "shipping-labels.pdf")
    download_path.replace(target)
    if target.suffix.lower() == ".pdf":
        return [target] if target.stat().st_size else []
    if target.suffix.lower() == ".zip":
        extracted: list[Path] = []
        with zipfile.ZipFile(target) as archive:
            for member in archive.infolist():
                name = Path(member.filename)
                if name.suffix.lower() != ".pdf" or member.is_dir():
                    continue
                # Do not extract paths supplied by the archive.
                out = DOWNLOADS / re.sub(r"[^A-Za-z0-9._-]", "_", name.name)
                with archive.open(member) as src, out.open("wb") as dst:
                    dst.write(src.read())
                if out.stat().st_size:
                    extracted.append(out)
        return extracted
    raise RuntimeError(f"Downloaded file type is not supported: {target.suffix or 'unknown'}")


def main() -> int:
    required("TELEGRAM_BOT_TOKEN")
    required("TELEGRAM_CHAT_ID")
    required("MEESHO_COOKIE_JSON")
    enable_actions = env("ENABLE_ORDER_ACTIONS", "false").lower() == "true"

    page = None
    browser = None
    context = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 1000})
            load_cookies(context)
            page = context.new_page()
            page.goto(BASE_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2500)
            if is_login_or_challenge(page):
                raise RuntimeError("Meesho session expired or login/OTP/security verification is required. Refresh cookies manually; no challenge will be bypassed.")

            if not enable_actions:
                send_message("🔎 Meesho session check passed. Order-changing actions are currently DISABLED. Configure and verify selectors, then set ENABLE_ORDER_ACTIONS=true to enable processing.")
                return 0

            pending_url = check_meesho_url(PENDING_URL, "MEESHO_PENDING_URL")
            ready_url = check_meesho_url(READY_URL, "MEESHO_READY_URL")
            page.goto(pending_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)
            if is_login_or_challenge(page):
                raise RuntimeError("Meesho session expired or verification is required on Pending Orders page.")

            row_selector = env("PENDING_ORDER_ROW_SELECTOR")
            if not row_selector:
                raise RuntimeError("PENDING_ORDER_ROW_SELECTOR is not configured; refusing to guess pending order count.")
            pending_count = page.locator(row_selector).count()
            if pending_count == 0:
                send_message("✅ Meesho check completed: 0 pending orders found.")
                return 0

            configured_locator(page, "PENDING_SELECT_ALL_SELECTOR", "Pending Select All").click()
            configured_locator(page, "ACCEPT_BUTTON_SELECTOR", "Accept / Ready to Ship").click()
            configured_locator(page, "CONFIRM_BUTTON_SELECTOR", "confirmation button").click()
            page.wait_for_timeout(2000)

            page.goto(ready_url, wait_until="domcontentloaded", timeout=60000)
            if is_login_or_challenge(page):
                raise RuntimeError("Meesho session expired or verification is required on Ready to Ship page.")
            configured_locator(page, "READY_SELECT_ALL_SELECTOR", "Ready to Ship Select All").click()
            button = configured_locator(page, "DOWNLOAD_LABELS_BUTTON_SELECTOR", "Download labels")
            with page.expect_download(timeout=90000) as info:
                button.click()
            download = info.value
            temp = Path(download.path())
            if not temp or not temp.exists():
                raise RuntimeError("Meesho did not produce a downloadable shipping-label file.")
            pdfs = extract_pdfs(temp, download.suggested_filename or "shipping-labels.pdf")
            if not pdfs:
                raise RuntimeError("No PDF shipping labels were found in the download.")
            for pdf in pdfs:
                send_document(pdf, f"Meesho shipping labels — {pending_count} pending order(s)")
            send_message(f"✅ Meesho run completed. Pending orders found: {pending_count}. PDF file(s) sent: {len(pdfs)}.")
            return 0
    except Exception as exc:
        # Never log cookies, tokens, or raw browser storage.
        print(f"Meesho automation failed: {type(exc).__name__}: {exc}")
        if page is not None:
            screenshot(page)
        try:
            send_message(f"🚨 Meesho automation failed: {type(exc).__name__}: {str(exc)[:700]}")
            send_failure_screenshot()
        except Exception as notify_exc:
            print(f"Telegram failure notification could not be delivered: {type(notify_exc).__name__}")
        return 1
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
