"""Run a disposable local admin-browser smoke test against an isolated instance.

The password is read from the process environment and is never printed. This
test-only browser does not use the production Publisher profile or Tistory.
"""

from __future__ import annotations

import json
import os
import sys
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright


def main() -> int:
    base_url = os.environ.get("BLOGPILOT_URL", "").rstrip("/")
    password = os.environ.get("BLOGPILOT_TEST_ADMIN_PASSWORD") or os.environ.get("ADMIN_TEST_PASSWORD", "")
    if not (
        base_url.startswith(("http://127.0.0.1:", "http://localhost:"))
        or base_url == "http://blogpilot_integration_app:8000"
        or base_url == "http://blogpilot-final-current-test:8000"
        or base_url == "http://blogpilot-final-ui-test:8000"
        or base_url == "http://blogpilot-final-ui-valid:8000"
    ):
        print("BLOGPILOT_URL must point to a loopback-only test service", file=sys.stderr)
        return 2
    if len(password) < 8:
        print("A local test admin password is required", file=sys.stderr)
        return 2

    checks: dict[str, object] = {"target": base_url}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, chromium_sandbox=False)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        response = page.goto(urljoin(base_url + "/", "login"), wait_until="domcontentloaded")
        assert response and response.status == 200, "login page did not load"
        page.locator("#password").fill(password)
        page.get_by_role("button", name="로그인").click()
        page.wait_for_url(base_url + "/")
        checks["login"] = True

        dashboard = page.locator("body").inner_text()
        assert "BlogPilot" in dashboard
        checks["dashboard"] = True
        page.goto(urljoin(base_url + "/", "operations"), wait_until="domcontentloaded")
        assert page.get_by_role("heading", name="운영 및 예약 작업").is_visible()
        for element_id in (
            "collection-enabled", "ai-generation-enabled", "minimum-score",
            "daily-generation-limit", "daily-publication-limit",
            "automatic-approval-enabled", "automation-paused",
            "discord-notifications-enabled", "check-release", "approve-release",
        ):
            assert page.locator(f"#{element_id}").count() == 1, f"missing UI control: {element_id}"
        checks["operations_controls"] = True

        original_score = int(page.locator("#minimum-score").input_value())
        changed_score = original_score - 1 if original_score == 100 else original_score + 1
        page.locator("#minimum-score").fill(str(changed_score))
        page.locator("#schedule-form button[type=submit]").click()
        page.wait_for_load_state("domcontentloaded")
        assert int(page.locator("#minimum-score").input_value()) == changed_score
        page.reload(wait_until="domcontentloaded")
        assert int(page.locator("#minimum-score").input_value()) == changed_score
        page.locator("#minimum-score").fill(str(original_score))
        page.locator("#schedule-form button[type=submit]").click()
        page.wait_for_load_state("domcontentloaded")
        assert int(page.locator("#minimum-score").input_value()) == original_score
        checks["setting_saved_and_restored"] = True

        with page.expect_response(
            lambda item: item.url.endswith("/api/v1/admin/releases/latest"), timeout=25000
        ) as release_response:
            page.locator("#check-release").click()
        release_data = release_response.value.json()
        page.wait_for_function("document.querySelector('#release-result').textContent.includes('현재 v')")
        checks["github_release_check_ui"] = {
            "tag": release_data.get("tag"),
            "checks": release_data.get("checks"),
            "update_available": release_data.get("update_available"),
        }

        for path in ("/legacy-posts", "/articles"):
            response = page.goto(urljoin(base_url + "/", path.lstrip("/")), wait_until="domcontentloaded")
            assert response and response.status == 200, f"admin screen failed: {path}"
        checks["legacy_and_article_screens"] = True
        sources_response = page.request.get(urljoin(base_url + "/", "api/v1/sources"))
        if sources_response.ok:
            sources = sources_response.json()
            if sources:
                source_id = sources[0]["id"]
                response = page.goto(
                    urljoin(base_url + "/", f"generation-jobs/new?source_item_id={source_id}"),
                    wait_until="domcontentloaded",
                )
                assert response and response.status == 200, "generation request screen failed"
                checks["generation_request_screen"] = True
        token = os.environ.get("HOMEPILOT_STATUS_TOKEN", "")
        if token:
            response = page.request.get(
                urljoin(base_url + "/", "api/v1/monitoring/homepilot"),
                headers={"X-HomePilot-Token": token},
            )
            assert response.status == 200, "HomePilot read-only API did not authenticate"
            checks["homepilot_read_only_api"] = True
        else:
            checks["homepilot_read_only_api"] = "not configured"

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="domcontentloaded")
        dimensions = page.evaluate("({width: innerWidth, document: document.documentElement.scrollWidth})")
        checks["mobile_no_horizontal_overflow"] = dimensions["document"] <= dimensions["width"] + 2
        assert checks["mobile_no_horizontal_overflow"], "mobile layout overflows horizontally"

        page.goto(urljoin(base_url + "/", "articles"), wait_until="domcontentloaded")
        assert page.locator("body").inner_text()
        checks["article_list"] = True
        page.goto(base_url + "/", wait_until="domcontentloaded")
        page.locator("form[action='/logout'] button").click()
        page.wait_for_url("**/login")
        assert page.locator("#password").is_visible()
        checks["logout"] = True
        context.close()
        browser.close()
    print(json.dumps(checks, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
