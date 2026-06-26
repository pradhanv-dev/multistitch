"""End-to-end smoke test for the GitHub Pages demo.

Uses Playwright to:
1. Load the demo page
2. Upload two sample CSVs (programmatically)
3. Click "Merge files"
4. Verify the preview table renders with the expected header
5. Verify a download is offered
"""

import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright


DEMO_URL = "http://localhost:8765/index.html"
FIX = Path(__file__).parent / "fixtures"


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(accept_downloads=True)
        page = await ctx.new_page()

        # Capture console errors
        errors = []
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda msg: msg.type == "error" and errors.append(f"console.error: {msg.text}"))

        # 1. Load the page
        await page.goto(DEMO_URL, wait_until="networkidle")
        title = await page.title()
        print(f"[OK] Page loaded, title: {title!r}")
        assert "multistitch" in title

        # 2. Upload the two real fixtures (q1 has "Customer Name", q2 has "name")
        q1 = FIX / "customers_q1.csv"
        q2 = FIX / "customers_q2.csv"
        assert q1.exists() and q2.exists(), f"fixtures missing: {q1}, {q2}"

        await page.set_input_files("#file-input", [str(q1), str(q2)])

        # Wait for the file list to populate
        await page.wait_for_selector("#file-list li", timeout=5000)
        n_files = await page.locator("#file-list li").count()
        print(f"[OK] {n_files} file(s) staged")
        assert n_files == 2

        # 3. Click Merge
        await page.click("#merge-btn")

        # Wait for preview to appear
        await page.wait_for_selector("#step-preview:not([hidden])", timeout=5000)
        print("[OK] Preview rendered")

        # 4. Verify the header contains Source file + customer_name (fuzzy merge!)
        header_cells = await page.locator("#preview-table thead th").all_text_contents()
        print(f"[OK] Preview header: {header_cells}")
        assert header_cells[0] == "Source file", f"first col should be 'Source file', got {header_cells[0]}"
        assert "customer_name" in header_cells, f"fuzzy reconciliation failed: {header_cells}"
        assert "email" in header_cells
        assert "amount" in header_cells

        # 5. Verify data rows rendered (should be 6)
        row_count = await page.locator("#preview-table tbody tr").count()
        print(f"[OK] {row_count} data row(s) in preview (capped at 100)")
        assert row_count == 6, f"expected 6 rows, got {row_count}"

        # 6. Verify reconciliation panel rendered
        recon_text = await page.locator("#reconciliation").text_content()
        print(f"[OK] Reconciliation: {recon_text[:80]}...")
        assert "customer_name" in recon_text

        # 7. Test download
        async with page.expect_download() as dl_info:
            await page.click("#download-btn")
        dl = await dl_info.value
        dl_path = await dl.path()
        dl_bytes = Path(dl_path).read_bytes()
        print(f"[OK] Download triggered, {len(dl_bytes)} bytes")
        assert dl_bytes[:3] == bytes([0xEF, 0xBB, 0xBF]), "download missing UTF-8 BOM"
        dl_text = dl_bytes.decode("utf-8-sig")
        first_line = dl_text.splitlines()[0]
        assert first_line.startswith("Source file,"), f"download bad header: {first_line!r}"

        # 8. No console errors
        if errors:
            print(f"[FAIL] Console errors: {errors}")
            sys.exit(1)
        print("[OK] No console errors")

        await browser.close()
        print("\n=== ALL SMOKE TESTS PASSED ===")


if __name__ == "__main__":
    asyncio.run(main())
