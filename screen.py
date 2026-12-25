"""Pixel capture, OCR geometry, and guarded browser-local pointer operations."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import contextlib
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat, BitmapAlphaMode
from winrt.windows.security.cryptography import CryptographicBuffer
from winrt.windows.globalization import Language
from backend import HOME, check
os.environ["OMP_THREAD_LIMIT"] = "2"
from tesserocr import PyTessBaseAPI, PSM, RIL, iterate_level

def norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold().replace("’", "'").replace("−", "-"))


@dataclass
class Line:
    text: str
    x: int
    y: int
    right: int
    bottom: int

    def center(self):
        return ((self.x + self.right) // 2, (self.y + self.bottom) // 2)


class OCR:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pixel-ocr")
        self.tess = PyTessBaseAPI(path=str(HOME/"tessdata"), lang="eng", psm=PSM.SINGLE_BLOCK)
        self.engine = OcrEngine.try_create_from_language(Language("en-US"))
        if self.engine is None:
            raise RuntimeError("Install English OCR in Windows language settings, then start again.")

    async def _scan(self, im, scale):
        scale = min(scale, OcrEngine.max_image_dimension / max(im.size))
        if scale != 1:
            im = im.resize(tuple(round(s * scale) for s in im.size), Image.Resampling.LANCZOS)
        buf = CryptographicBuffer.create_from_byte_array(im.convert("RGBA").tobytes("raw", "BGRA"))
        bitmap = SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.BGRA8,
                                                        *im.size, BitmapAlphaMode.IGNORE)
        try:
            result = await self.engine.recognize_async(bitmap)
            words = []
            for line in result.lines:
                for word in line.words:
                    rect = word.bounding_rect
                    words.append(Line(word.text, *(round(i / scale) for i in (
                        rect.x, rect.y, rect.x + rect.width, rect.y + rect.height))))
            return words
        finally:
            bitmap.close()

    def read(self, im, scale=1.0):
        words = self.pool.submit(lambda: asyncio.run(self._scan(im, scale))).result()
        return self.rows(words)

    def printed(self, im, scale=1, threshold=147):
        page = im.convert("L")
        if scale != 1:
            page = page.resize(tuple(round(s*scale) for s in page.size), Image.Resampling.LANCZOS)
        page = page.point(lambda i: 255 if i > threshold else 0)
        self.tess.SetImage(page)
        self.tess.Recognize()
        iterator = self.tess.GetIterator()
        words = []
        if iterator:
            for entry in iterate_level(iterator,RIL.WORD):
                if not entry.Empty(RIL.WORD):
                    text = entry.GetUTF8Text(RIL.WORD).strip()
                    if text:
                        words.append(Line(text,*(round(s/scale) for s in entry.BoundingBox(RIL.WORD))))
        self.tess.Clear()
        return self.rows(words)

    @staticmethod
    def rows(words):
        rows = []
        for word in sorted(words, key=lambda w: w.center()[1]):
            if rows and abs(rows[-1][0].center()[1] - word.center()[1]) <= 12:
                rows[-1].append(word)
            else:
                rows.append([word])
        return [Line(" ".join(w.text for w in sorted(row, key=lambda w:w.x)),
                     min(w.x for w in row), min(w.y for w in row), max(w.right for w in row),
                     max(w.bottom for w in row)) for row in rows], words


@contextlib.contextmanager
def browser_session(engine, url, stop):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(HOME / "browsers")
    with sync_playwright() as pw:
        opts = {}
        binary = pw.chromium
        if engine == "firefox":
            binary = pw.firefox
        elif engine == "brave":
            choices = [Path(os.environ.get(name, "")) / "BraveSoftware/Brave-Browser/Application/brave.exe"
                       for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
            found = next((path for path in choices if path.is_file()), None)
            if not found:
                raise RuntimeError("Brave is not installed. Choose another engine.")
            opts["executable_path"] = str(found)
        elif engine == "chrome":
            opts["channel"] = "chrome"
        elif engine != "chromium":
            raise RuntimeError("Unsupported browser.")
        browser = binary.launch(headless=True, **opts)
        try:
            ctx = browser.new_context(viewport={"width": 1000, "height": 740},
                                      device_scale_factor=1, service_workers="block",
                                      accept_downloads=False, permissions=[], reduced_motion="reduce")
            page = ctx.new_page()
            blocked = []
            scope = urlsplit(url)
            def route(r):
                req = r.request
                dest = urlsplit(req.url)
                allowed = (req.url == url and req.method in ("GET","POST") and
                           req.frame == page.main_frame)
                if (not req.is_navigation_request() and req.method == "GET" and
                        req.resource_type in {"stylesheet", "image", "font", "script"} and
                        (scope.scheme,scope.netloc) == (dest.scheme,dest.netloc)):
                    allowed = True
                if not allowed or stop.is_set():
                    if req.is_navigation_request():
                        blocked.append(True)
                    r.abort()
                else:
                    # Playwright normally follows redirect chains without another route callback.
                    res = r.fetch(max_redirects=0, timeout=7000)
                    try:
                        if 300 <= res.status < 400 and not (
                                res.status == 303 and req.is_navigation_request() and
                                req.method=="POST" and res.headers.get("location") in (url,scope.path)):
                            blocked.append(True)
                            r.abort()
                        else:
                            r.fulfill(response=res)
                    finally:
                        res.dispose()
            ctx.route("**/*", route)
            ctx.route_web_socket("**/*", lambda ws:ws.close())
            def unexpected_window(p):
                if p != page:
                    blocked.append(True)
                    p.close()
            def unexpected_dialog(d):
                blocked.append(True)
                d.dismiss()
            ctx.on("page", unexpected_window)
            page.on("dialog", unexpected_dialog)
            page.set_default_timeout(7000)
            check(stop)
            response = page.goto(url, wait_until="load")
            if not response or not response.ok:
                raise RuntimeError("The bundled test page did not load.")
            yield Screen(page, url, stop, blocked)
        finally:
            browser.close()


class Screen:
    def __init__(self, page, url, stop, blocked):
        self.page, self.url, self.stop, self.blocked = page, url, stop, blocked

    def guard(self):
        check(self.stop)
        if self.blocked or self.page.url != self.url or len(self.page.frames) != 1:
            raise RuntimeError("The browser left the test page or content was embedded. Run stopped.")

    def capture(self):
        self.guard()
        data = self.page.screenshot(full_page=True, timeout=6000, animations="disabled", caret="hide")
        self.guard()
        im = Image.open(io.BytesIO(data))
        if im.width != 1000 or im.height > 3000:
            raise RuntimeError("Unsupported screen dimensions. No input sent.")
        if self.page.viewport_size["height"] < im.height:
            # Expand only this offscreen viewport to include the scrollable page.
            self.page.set_viewport_size({"width":1000, "height":min(im.height + 12, 3000)})
            self.page.wait_for_timeout(80)
            im = Image.open(io.BytesIO(self.page.screenshot(full_page=True, caret="hide")))
            if im.size != tuple(self.page.viewport_size.values()):
                raise RuntimeError("Layout moved during scrolling. Stopping.")
        self.guard()
        return im.convert("RGB")

    def stable(self, previous=None):
        last = None
        for _ in range(28):
            current = self.capture()
            digest = hashlib.sha256(current.tobytes()).digest()
            if digest != previous and digest == last:
                return current, digest
            last = digest
            self.page.wait_for_timeout(130)
        raise RuntimeError("No stable new question appeared. No submission was retried.")

    def click(self, target):
        self.guard()
        x, y = target.center()
        if not 0 < x < 1000 or not 0 < y < self.page.viewport_size["height"]:
            raise RuntimeError("Control outside the test screen.")
        self.page.mouse.click(x, y)

    def submit(self, frame, q, answer):
        # Reject late changes to the question before sending any input.
        original = self.capture()
        if original.size != frame.size or ImageChops.difference(original, frame).getbbox():
            raise RuntimeError("Question changed during analysis. No response submitted.")
        if not answer:
            if not q.skip:
                raise RuntimeError("Uncertain response, no unambiguous skip button.")
            self.click(q.skip)
            return
        for value in answer:
            target = q.targets[value] if q.choices else q.field
            self.click(target)
            if not q.choices:
                self.guard()
                self.page.keyboard.insert_text(value)
            self.page.wait_for_timeout(75)
            after = self.capture()
            if original.size != after.size:
                raise RuntimeError("The page moved after a selection.")
            # Chrome/Brave may antialias a previously focused border by up to five
            # channel levels. Genuine selection changes still need visible contrast.
            diff = ImageChops.difference(original, after).point(lambda level: 255 if level>8 else 0)
            y = target.center()[1]
            if (diff.crop((0, 0, 1000, max(0,y-58))).getbbox() or
                diff.crop((0, min(y+58,after.height), 1000,after.height)).getbbox() or
                not diff.crop((max(target.x-30,0), y-18, min(target.right+30,1000), y+18)).getbbox()):
                raise RuntimeError("Selection could not be verified visually. Stopped before Next.")
            original = after
        self.click(q.next)
