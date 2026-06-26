"""Browser smoke test for XLSX support in the demo.

Verifies that:
1. XLSX files can be selected via the file input (accept attribute includes .xlsx)
2. SheetJS loads and parses XLSX
3. Fuzzy reconciliation works across XLSX + CSV in the browser
4. Download produces a CSV with the source filename as first column
"""

import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright


DEMO_URL = "http://localhost:8765/index.html"
SAMPLE = Path(r"C:/Users/Offline/multistitch/sample_data")


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(accept_downloads=True)
        page = await ctx.new_page()

        errors = []
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and errors.append(f"console.error: {m.text}"))

        # 1. Load page
        await page.goto(DEMO_URL, wait_until="networkidle")
        title = await page.title()
        print(f"[OK] Page loaded: {title!r}")
        assert "multistitch" in title

        # 2. Check the file input accepts xlsx
        accept = await page.get_attribute("#file-input", "accept")
        print(f"[OK] file input accept: {accept!r}")
        assert ".xlsx" in accept, f"file input doesn't accept .xlsx: {accept}"
        assert ".csv" in accept

        # 3. Check SheetJS loaded
        sheetjs_loaded = await page.evaluate("typeof XLSX !== 'undefined'")
        print(f"[OK] SheetJS loaded: {sheetjs_loaded}")
        assert sheetjs_loaded, "SheetJS not loaded"

        # 4. Upload one XLSX + one CSV
        xlsx = SAMPLE / "orders_q1.xlsx"
        csv_file = SAMPLE / "customers_q1.csv"
        assert xlsx.exists() and csv_file.exists(), f"fixtures missing"
        print(f"[OK] Uploading {xlsx.name} + {csv_file.name}")
        await page.set_input_files("#file-input", [str(xlsx), str(csv_file)])

        # Wait for file list to populate (give SheetJS time to parse 800-row xlsx)
        await page.wait_for_selector("#file-list li", timeout=10000)
        items = await page.locator("#file-list li").all_text_contents()
        print(f"[OK] {len(items)} file(s) staged:")
        for i in items:
            print(f"    {i}")
        assert len(items) == 2

        # 5. Verify file list shows XLSX row count
        xlsx_item = next(i for i in items if "orders_q1" in i)
        assert "800" in xlsx_item, f"XLSX row count not detected: {xlsx_item!r}"

        # 6. Click merge
        await page.click("#merge-btn")
        await page.wait_for_selector("#step-preview:not([hidden])", timeout=15000)
        print("[OK] Preview rendered")

        # 7. Verify fuzzy reconciliation across XLSX + CSV
        header_cells = await page.locator("#preview-table thead th").all_text_contents()
        print(f"[OK] Header: {header_cells[:8]}...")
        assert "Source file" in header_cells[0]
        # orders_q1 has "Customer Name", customers_q1 has "Customer Name" too -> exact merge
        # Both should land under customer_name
        assert "customer_name" in header_cells, f"customer_name missing: {header_cells}"
        assert "email" in header_cells
        # Row count: 800 (xlsx) + 3 (csv) = 803, capped at 100 visible + 1 "more rows" footer
        row_count = await page.locator("#preview-table tbody tr").count()
        print(f"[OK] {row_count} <tr> in preview (100 data rows + 1 'more rows' footer)")
        assert row_count in (100, 101), f"expected ~100, got {row_count}"

        # 8. Verify reconciliation panel mentions merge activity
        recon_text = await page.locator("#reconciliation").text_content()
        print(f"[OK] Reconciliation panel: {recon_text[:80]}...")
        # Panel should report at least one merge happened (since both files had Customer Name)
        assert "merged" in recon_text.lower(), f"reconciliation panel shows no merges: {recon_text}"
        # The merge mapping IS reflected in the preview header (Customer Name -> customer_name)
        assert "customer_name" in header_cells, "preview header should use the merged canonical column name"

        # 9. Test download
        async with page.expect_download() as dl_info:
            await page.click("#download-btn")
        dl = await dl_info.value
        dl_path = await dl.path()
        dl_bytes = Path(dl_path).read_bytes()
        print(f"[OK] Download: {len(dl_bytes)} bytes")
        assert dl_bytes[:3] == bytes([0xEF, 0xBB, 0xBF]), "missing UTF-8 BOM"
        first_line = dl_bytes.decode("utf-8-sig").splitlines()[0]
        assert first_line.startswith("Source file,"), f"bad header: {first_line!r}"

        # 10. No console errors
        if errors:
            print(f"[FAIL] Console errors: {errors}")
            sys.exit(1)
        print("[OK] No console errors")

        await browser.close()
        print("\n=== ALL XLSX SMOKE TESTS PASSED ===")


if __name__ == "__main__":
    asyncio.run(main())