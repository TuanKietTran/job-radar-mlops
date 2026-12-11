"""Generic real form filler via Playwright (optional import).

Uses the user's own session (``storage_state`` path). A CAPTCHA / MFA
element is never solved: it is returned as a ``challenge`` result.
No stealth, no proxies. Refuses unless real submissions are allowed
by settings and policy allows the action.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from radar.db import new_id

from .base import Field, Result, SubmissionAdapter

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - playwright is optional
    sync_playwright = None

CAPTCHA_SELECTORS = (
    'iframe[title="reCAPTCHA"]',
    'iframe[src*="recaptcha"]',
    'iframe[src*="hcaptcha"]',
    '[data-testid="captcha"]',
    '.g-recaptcha',
    '#captcha',
    'iframe[src*="challenges.cloudflare.com"]',
    'input[autocomplete="one-time-code"]',
    'input[name*="otp"]',
)

SUBMIT_SELECTORS = (
    'button[type="submit"]',
    'input[type="submit"]',
    'button:has-text("Submit")',
    'button:has-text("Apply")',
)


class PlaywrightAdapter(SubmissionAdapter):
    """Real adapter (real=True). Requires explicit opt-in."""

    name = "playwright"
    real = True

    def __init__(
        self,
        storage_state: str | None = None,
        timeout_ms: int = 30000,
        confirmation_selector: str | None = None,
        dry_run: bool = False,
    ) -> None:
        self.storage_state = storage_state
        self.timeout_ms = timeout_ms
        self.confirmation_selector = confirmation_selector
        self.dry_run = dry_run

    def inspect(self, opp: dict[str, Any]) -> list[Field]:
        return [
            Field(name="full_name", label="Full name", required=True),
            Field(name="email", label="Email", field_type="email", required=True),
            Field(name="cover_letter", label="Cover letter", field_type="textarea"),
        ]

    def _real_allowed(self, opp: dict[str, Any]) -> str | None:
        """Return an error string when a real submission is not allowed."""
        from radar.config import load_settings

        if not self.dry_run and not load_settings().radar_allow_real_submissions:
            return "real submissions are disabled (RADAR_ALLOW_REAL_SUBMISSIONS=false)"
        # Policy is enforced by radar.submissions.service before execute;
        # the adapter only re-checks the settings opt-in (it has no conn).
        return None

    def submit(
        self,
        opp: dict[str, Any],
        proposal: dict[str, Any] | None,
        values: dict[str, Any],
        checkpoint: dict[str, Any] | None = None,
    ) -> Result:
        blocked = self._real_allowed(opp)
        if blocked is not None:
            return Result(status="failed", error=blocked)
        if sync_playwright is None:
            return Result(status="failed", error="playwright is not installed")
        url = opp.get("canonical_url") or opp.get("url")
        if not url:
            return Result(status="failed", error="opportunity has no canonical_url")
        if urlparse(url).scheme not in ("http", "https"):
            return Result(status="failed", error="application URL must use HTTP or HTTPS")
        dispatched = False
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, **(
                    {"executable_path": os.environ["RADAR_BROWSER_EXECUTABLE"]}
                    if os.getenv("RADAR_BROWSER_EXECUTABLE") else {}))
                try:
                    context = browser.new_context(storage_state=self.storage_state)
                    page = context.new_page()
                    page.goto(url, timeout=self.timeout_ms)
                    answers = (checkpoint or {}).get("answers") or {}
                    if isinstance(answers, dict):
                        values = {**values, **answers}

                    def screenshot():
                        from radar.config import load_settings
                        base = Path(load_settings().radar_db).parent / "receipts"
                        base.mkdir(parents=True, exist_ok=True)
                        path = base / (new_id("browser") + ".png")
                        page.screenshot(path=str(path), full_page=True)
                        return str(path)

                    def challenge(kind, **extra):
                        return Result(status="challenge", challenge_kind=kind,
                                      checkpoint={"url": page.url, "values": dict(values), **extra},
                                      screenshot_path=screenshot())

                    # A human must complete verification in their own authorized
                    # session; a checkpoint flag never bypasses these checks.
                    for selector in CAPTCHA_SELECTORS:
                        if page.query_selector(selector) is not None:
                            return challenge("verification")
                    if page.query_selector('input[type="password"]') is not None:
                        return challenge("login_required")
                    missing = []
                    fields = page.query_selector_all("input,textarea,select")
                    for field in fields:
                        if not field.is_visible():
                            continue
                        name = field.get_attribute("name") or field.get_attribute("id")
                        field_type = (field.get_attribute("type") or "text").lower()
                        required = field.get_attribute("required") is not None or field.get_attribute("aria-required") == "true"
                        if name and name in values and values[name] is not None:
                            value = values[name]
                            if field_type in ("checkbox", "radio"):
                                # Only an explicit human answer may accept consent.
                                if name in answers and value is True:
                                    field.check()
                                elif required and not field.is_checked():
                                    missing.append(name)
                            elif field_type == "file":
                                if required:
                                    missing.append(name)
                            elif field.evaluate("el => el.tagName.toLowerCase()") == "select":
                                field.select_option(str(value))
                            elif field_type not in ("submit", "button", "hidden"):
                                field.fill(str(value))
                        elif required and not field.input_value():
                            missing.append(name or "unnamed required field")
                    if missing:
                        return challenge("needs_answer", missing_fields=missing)
                    if self.dry_run:
                        return challenge("dry_run", ready=True)
                    if not self.confirmation_selector:
                        return Result(status="failed", error="configure confirmation_selector before dispatch",
                                      checkpoint={"dispatch_started": False}, screenshot_path=screenshot())
                    button = next((page.query_selector(s) for s in SUBMIT_SELECTORS if page.query_selector(s) is not None), None)
                    if button is None:
                        return Result(status="failed", error="no submit button found", checkpoint={"dispatch_started": False})
                    dispatched = True
                    button.click()
                    for selector in CAPTCHA_SELECTORS:
                        if page.query_selector(selector) is not None:
                            return challenge("verification")
                    page.wait_for_selector(self.confirmation_selector, state="visible", timeout=self.timeout_ms)
                    receipt = "playwright:" + page.url + "#" + str(opp.get("idempotency_key") or opp.get("id"))
                    return Result(status="submitted", receipt=receipt, screenshot_path=screenshot())
                finally:
                    browser.close()
        except Exception as exc:
            return Result(status="failed", error=str(exc), checkpoint={"dispatch_started": dispatched})
