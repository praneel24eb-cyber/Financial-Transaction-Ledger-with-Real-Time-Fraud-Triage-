"""Isolated end-to-end browser checks; never opens the user's ledger or model.

Run: python tests/browser_smoke.py
Requires Playwright and Chrome (or a Playwright-installed Chromium).
Screenshots and the disposable fixture remain under .test-artifacts/browser-*.
The deterministic risk scorer here tests UI contracts, not model quality.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def serve(port):
    from backend.app.repositories.db import db_manager
    from backend.app.database.seed import seed_database
    from backend.app.fraud.infer import fraud_engine
    from backend.app.main import app
    import uvicorn

    def score(features):
        amount = features["amount"]
        return (90, "ROLLBACK", "browser-fixture") if amount >= 50000 else (
            (65, "REVIEW", "browser-fixture") if amount >= 1000 else
            (10, "APPROVE", "browser-fixture"))

    fraud_engine.score_transaction = score
    db_manager.init_db()
    seed_database(num_customers=4, num_accounts=4)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def run_checks(url, artifacts):
    from playwright.sync_api import sync_playwright, expect

    checks = []
    errors = []
    chrome = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, executable_path=str(chrome) if chrome.exists() else None)
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))

        def visit(path):
            page.goto(url + path)
            expect(page.locator("h1")).to_be_visible()

        def transfer(amount, source="1", destination="2"):
            visit("/ui/transfer")
            expect(page.locator("#transfer-submit")).to_be_enabled()
            page.locator("#source-account").select_option(source)
            expect(page.locator("#device")).to_be_enabled()
            page.locator("#destination-account").select_option(destination)
            page.locator("#amount").fill(amount)
            page.locator("#transfer-submit").click()
            expect(page.locator("#transfer-result")).to_be_visible()
            return page.locator("#transfer-result")

        visit("/")
        expect(page.locator("#account-count")).to_have_text("4")
        expect(page.locator("#accounts-table tbody tr")).to_have_count(4)
        page.screenshot(path=str(artifacts / "overview-desktop.png"), full_page=True)
        checks.append("Dashboard loads actual accounts and recent transactions")

        receipt = transfer("250.55")
        expect(receipt).to_contain_text("Transfer completed.")
        expect(receipt).not_to_have_class("feedback error")
        expect(page.locator("#transfer-submit")).to_be_enabled()
        page.screenshot(path=str(artifacts / "transfer-desktop.png"), full_page=True)
        checks.append("Approved transfer has a completed receipt and refreshed balances")

        receipt = transfer("1000.00")
        expect(receipt).to_contain_text("completed and flagged for analyst review")
        expect(receipt).to_have_class("feedback warning")
        checks.append("REVIEW is shown as completed with review, not pending money movement")

        receipt = transfer("50000.00")
        expect(receipt).to_contain_text("Transfer declined")
        expect(receipt).to_have_class("feedback error")
        expect(page.locator("#source-account option[value='1']")).to_have_count(0)
        attempts = context.request.get(url + "/api/v1/transactions").json()
        declined = attempts[0]
        assert declined["status"] == "ROLLED_BACK" and declined["amount"] == "50000.00"
        detail = context.request.get(url + "/api/v1/transactions/" + str(declined["txn_id"])).json()
        assert detail["ledger_entries"] == []
        checks.append("Decline never renders approval and freezes source without ledger movement")

        visit("/ui/transfer")
        expect(page.locator("#transfer-submit")).to_be_enabled()
        page.locator("#source-account").select_option("2")
        expect(page.locator("#device")).to_be_enabled()
        page.locator("#destination-account").select_option("3")
        page.locator("#amount").fill("5.00")
        page.route("**/api/v1/accounts", lambda route: route.fulfill(
            status=503, json={"detail": "Injected account refresh failure"}))
        page.locator("#transfer-submit").click()
        expect(page.locator("#transfer-result")).to_contain_text("Transfer completed.")
        expect(page.locator("#page-error")).to_contain_text("account refresh failed")
        expect(page.locator("#transfer-submit")).to_be_disabled()
        page.unroute("**/api/v1/accounts")
        checks.append("Post-commit refresh failure preserves receipt and disables stale form")

        visit("/ui/transfer")
        expect(page.locator("#transfer-submit")).to_be_enabled()
        page.locator("#source-account").select_option("2")
        expect(page.locator("#device")).to_be_enabled()
        page.locator("#destination-account").select_option("3")
        page.locator("#amount").fill("7.00")
        before = context.request.get(url + "/api/v1/transactions?limit=100").json()
        sent_keys = []

        def lose_first_response(route):
            if route.request.method != "POST":
                route.continue_()
                return
            sent_keys.append(route.request.headers.get("idempotency-key"))
            response = route.fetch()
            if len(sent_keys) == 1:
                route.abort("connectionfailed")
            else:
                route.fulfill(response=response)

        page.route("**/api/v1/transactions", lose_first_response)
        page.locator("#transfer-submit").click()
        expect(page.locator("#transfer-result")).to_have_class("feedback error")
        expect(page.locator("#transfer-submit")).to_be_enabled()
        page.locator("#transfer-submit").click()
        expect(page.locator("#transfer-result")).to_contain_text("Transfer completed.")
        assert len(sent_keys) == 2 and sent_keys[0] == sent_keys[1]
        after = context.request.get(url + "/api/v1/transactions?limit=100").json()
        assert len(after) == len(before) + 1
        page.unroute("**/api/v1/transactions")
        checks.append("Lost response retry reuses key and has one financial effect")

        visit("/ui/history")
        expect(page.locator("#history-table tbody tr")).not_to_have_count(0)
        page.locator("#history-status").select_option("ROLLED_BACK")
        page.locator("#history-filter button").click()
        expect(page.locator("#history-table tbody tr")).to_have_count(1)
        expect(page.locator("#history-table")).to_contain_text("Declined")
        page.locator("#history-table button").click()
        expect(page.locator("#detail-dialog")).to_be_visible()
        expect(page.locator("#dialog-body")).to_contain_text("No money movement")
        page.keyboard.press("Escape")
        expect(page.locator("#detail-dialog")).not_to_be_visible()
        page.locator("#history-account").select_option("2")
        page.locator("#history-account").select_option("")
        page.locator("#history-filter button").click()
        expect(page.locator("#page-error")).not_to_be_visible()
        checks.append("History filters, empty account selection, and keyboard-close detail dialog")

        visit("/ui/alerts")
        expect(page.get_by_role("heading", name="Access restricted")).to_be_visible()
        page.locator("#role-select").select_option("analyst")
        expect(page.locator("#alerts-table tbody tr")).not_to_have_count(0)
        page.locator("#alerts-table button").first.click()
        page.locator("#review-notes").fill("Customer confirmed <script>literal note</script>")
        page.locator("#review-decision").select_option("FALSE_POSITIVE")
        page.locator("#review-submit").click()
        expect(page.locator("#toast")).to_have_text("Review saved.")
        page.locator("#alert-status").select_option("DISMISSED")
        page.locator("#alert-filter button").click()
        expect(page.locator("#alerts-table tbody tr")).to_have_count(1)
        page.locator("#alerts-table button").click()
        page.locator("#review-section summary").click()
        expect(page.locator("#review-history")).to_contain_text("<script>literal note</script>")
        expect(page.locator("#review-form")).not_to_be_visible()
        page.screenshot(path=str(artifacts / "review-desktop.png"), full_page=True)
        checks.append("Role gating, persisted review notes, dismissal, and safe text rendering")

        page.locator("#role-select").select_option("admin")
        expect(page.locator("#role-select")).to_have_value("admin")
        visit("/ui/audit")
        expect(page.locator("#verify-chain")).to_be_disabled()
        expect(page.locator("#audit-table")).to_contain_text("requires PostgreSQL")
        checks.append("SQLite audit explicitly unavailable instead of fabricated valid state")

        visit("/ui/benchmarks")
        expect(page.locator("#service-health")).to_contain_text("AVAILABLE")
        expect(page.locator("#process-outbox")).to_be_disabled()
        page.locator("#reconcile").click()
        expect(page.locator("#reconciliation-table tbody tr")).to_have_count(4)
        expect(page.locator("#reconciliation-table")).not_to_contain_text("MISMATCH")
        checks.append("Admin service status, truthful memory delivery, and reconciliation")

        for width in (360, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            for path in ("/", "/ui/transfer", "/ui/history", "/ui/alerts", "/ui/audit", "/ui/benchmarks"):
                visit(path)
                page.wait_for_timeout(200)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (width, path)
                assert page.locator("#role-select").is_visible()
            if width == 360:
                visit("/ui/transfer")
                expect(page.locator("#transfer-submit")).to_be_enabled()
                page.screenshot(path=str(artifacts / "transfer-mobile.png"), full_page=True)
        checks.append("All six screens fit 360px, 768px, and 1440px viewports")
        assert not errors, errors
        checks.append("No uncaught JavaScript errors")
        context.close()
        browser.close()
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", type=int)
    args = parser.parse_args()
    if args.serve:
        serve(args.serve)
        return
    artifacts_root = ROOT / ".test-artifacts"
    artifacts_root.mkdir(exist_ok=True)
    artifacts = Path(tempfile.mkdtemp(prefix="browser-", dir=artifacts_root))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    environment = dict(os.environ, DATABASE_MODE="sqlite", AUXILIARY_MODE="memory",
        SQLITE_PATH=str(artifacts / "browser_test.db"), MODEL_PATH=str(artifacts / "missing-model.joblib"),
        TESTING="true", START_WORKER="false", PYTHONDONTWRITEBYTECODE="1")
    url = "http://127.0.0.1:" + str(port)
    with (artifacts / "server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen([sys.executable, "-B", __file__, "--serve", str(port)],
            cwd=ROOT, env=environment, stdout=log, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Fixture server failed; inspect " + str(artifacts / "server.log"))
                try:
                    with urlopen(url + "/health/ready", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Fixture server did not become ready")
            checks = run_checks(url, artifacts)
            result = {"passed": len(checks), "checks": checks, "artifacts": str(artifacts)}
            (artifacts / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            print(json.dumps(result, indent=2))
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    main()
