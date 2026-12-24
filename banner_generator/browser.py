"""Per-render Chromium resources for the template and HTML renderers."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from playwright.sync_api import Page


@contextmanager
def chromium_page(
    *, disable_javascript: bool = False, **context_options: Any
) -> Iterator[Page]:
    from playwright.sync_api import sync_playwright

    args = [
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--no-sandbox",
        "--single-process",
        # Single-process Chromium doesn't need the two Linux zygotes.
        "--no-zygote",
    ]
    if disable_javascript:
        args.append("--disable-javascript")

    # Chromium uses TMPDIR for shared-memory files when /dev/shm is unavailable.
    # Own that directory so files left by a failed browser exit are removed too.
    with TemporaryDirectory(prefix="banner-chromium-") as tmp_dir, sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=args, env={**os.environ, "TMPDIR": tmp_dir})
        try:
            context = browser.new_context(**context_options)
            try:
                yield context.new_page()
            finally:
                if browser.is_connected():
                    context.close()
        finally:
            browser.close()
