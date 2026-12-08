"""Capture screenshots of the web app for the report.

    python report/capture_screenshots.py

Starts the Streamlit app on a spare port, checks the example paragraph in
Microsoft Edge (through Playwright), and saves PNGs in report/figures/.
"""
from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
FIGURES = ROOT / "report" / "figures"
PORT = 8765


def wait_for_port(port: int, timeout: float = 90) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.5)
    raise TimeoutError(f"Streamlit did not start on port {port}")


def main() -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    server = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"), "--server.headless", "true",
         "--server.port", str(PORT), "--browser.gatherUsageStats", "false"],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for_port(PORT)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge")
            page = browser.new_page(viewport={"width": 1500, "height": 1900}, device_scale_factor=1.4)
            page.goto(f"http://localhost:{PORT}", wait_until="networkidle")
            page.get_by_role("button", name="Check facts").click()
            page.locator("details").first.wait_for(timeout=180_000)
            page.wait_for_timeout(2000)
            page.screenshot(path=FIGURES / "app_results.png")

            claim = page.locator("details", has_text="place of birth - Germany").first
            claim.locator("summary").click()
            page.wait_for_timeout(1000)
            claim.screenshot(path=FIGURES / "app_claim_detail.png")

            capital = page.locator("details", has_text="capital - Berlin").first
            capital.screenshot(path=FIGURES / "app_claim_capital.png")
            browser.close()
        print("Saved:", ", ".join(sorted(f.name for f in FIGURES.glob("*.png"))))
    finally:
        server.terminate()
        server.wait(timeout=30)


if __name__ == "__main__":
    main()
