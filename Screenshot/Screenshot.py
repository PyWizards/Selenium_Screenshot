import math
import time
import base64
from io import BytesIO
from typing import TYPE_CHECKING, Iterable, Optional, Union

from PIL import Image
from selenium.webdriver.remote.webelement import WebElement

if TYPE_CHECKING:  # only for type hints, avoids importing every driver at runtime
    from selenium.webdriver.remote.webdriver import WebDriver

# One round trip for the full document size
_PAGE_SIZE_JS = """
    return [
        Math.max(document.body.scrollWidth, document.documentElement.scrollWidth),
        Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)
    ];
"""

# Oldest Chrome/Edge supported; older versions lack the CDP features used here
MIN_CHROMIUM_VERSION = 100

# Chrome can't render one capture taller than this: past it the image repeats
# from the top. Taller clips are captured in strips of this height and joined.
_MAX_CAPTURE_PX = 16384

# Hide CSS selectors and WebElements in one call. Selectors are passed as
# arguments, never pasted into the script, so quotes in them can't break it.
_HIDE_JS = """
    const selectors = arguments[0], elements = arguments[1];
    selectors.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => { el.style.display = "none"; });
    });
    elements.forEach(el => { el.style.display = "none"; });
"""

# Element box in page (document) coordinates
_ELEMENT_RECT_JS = """
    const r = arguments[0].getBoundingClientRect();
    return [r.left + window.scrollX, r.top + window.scrollY, r.width, r.height];
"""

# Element box in page coordinates, plus whether the padded box is fully on
# screen with no fixed/sticky element over it. Then the visible viewport can be
# captured as is, which is much faster than rendering the whole page.
# Fixed content inside shadow roots or iframes is not seen by this check.
_ELEMENT_IN_VIEW_JS = """
    const el = arguments[0], pad = arguments[1];
    const r = el.getBoundingClientRect();
    const vw = document.documentElement.clientWidth;
    const vh = document.documentElement.clientHeight;
    const box = {left: r.left - pad, top: r.top - pad,
                 right: r.right + pad + 1, bottom: r.bottom + pad + 1};
    let ok = box.left >= 0 && box.top >= 0 && box.right <= vw && box.bottom <= vh;
    if (ok) {
        for (const n of document.body.getElementsByTagName("*")) {
            const pos = getComputedStyle(n).position;
            if ((pos !== "fixed" && pos !== "sticky") || n.contains(el) || el.contains(n)) continue;
            // Children move with a fixed/sticky parent, which may itself be 0x0
            for (const part of [n, ...n.getElementsByTagName("*")]) {
                const o = part.getBoundingClientRect();
                if (o.width && o.height && o.left < box.right && o.right > box.left
                        && o.top < box.bottom && o.bottom > box.top) { ok = false; break; }
            }
            if (!ok) break;
        }
    }
    return [r.left + window.scrollX, r.top + window.scrollY, r.width, r.height, ok];
"""


class Screenshot:
    def __init__(self, driver: "WebDriver", scroll_pause: float = 0.3):
        self.driver = driver
        self.scroll_pause = scroll_pause

    # ------------------------------------------------------------------ helpers

    def hide_elements(self, elements_or_selectors: Optional[Iterable[Union[str, WebElement]]]):
        """Hide elements via CSS selector or WebElement objects."""
        if not elements_or_selectors:
            return

        items = list(elements_or_selectors)
        selectors = [item for item in items if isinstance(item, str)]
        elements = [item for item in items if isinstance(item, WebElement)]
        if selectors or elements:
            self.driver.execute_script(_HIDE_JS, selectors, elements)

    def _scroll_to_bottom(self):
        last_height = 0
        while True:
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(self.scroll_pause)
            new_height = self.driver.execute_script("return document.body.scrollHeight")
            if new_height == last_height:
                break
            last_height = new_height

    def _get_page_dimensions(self):
        # Chromium: ask the browser for the document size (CSS px) instead of
        # trusting scrollWidth/scrollHeight, which odd overflow can skew
        if self._is_chromium():
            metrics = self.driver.execute_cdp_cmd("Page.getLayoutMetrics", {}) or {}
            size = metrics.get("cssContentSize")
            if not size:
                raise NotImplementedError(
                    "Selenium-Screenshot needs Chrome or Edge %d or newer" % MIN_CHROMIUM_VERSION)
            # round first so float noise (1000.0000001) does not add a blank pixel
            return math.ceil(round(size["width"], 3)), math.ceil(round(size["height"], 3))
        width, height = self.driver.execute_script(_PAGE_SIZE_JS)
        return width, height

    def _is_firefox(self) -> bool:
        # Newer Selenium gives Firefox an execute_cdp_cmd that only raises, so
        # check the browser name before looking for CDP
        caps = getattr(self.driver, "capabilities", None) or {}
        return (caps.get("browserName", "").lower() == "firefox"
                and hasattr(self.driver, "get_full_page_screenshot_as_png"))

    def _is_chromium(self) -> bool:
        return not self._is_firefox() and hasattr(self.driver, "execute_cdp_cmd")

    def _capture_chromium(self, clip: dict, beyond_viewport: bool = True) -> bytes:
        """Capture `clip` (page coordinates, CSS px) as PNG bytes via CDP.

        The viewport keeps its size, so CSS like `100vh` renders as the user
        sees it. Only the device scale factor is pinned to 1 (width/height 0
        mean "leave as is") so output pixels match CSS pixels as before.
        Clips taller than _MAX_CAPTURE_PX are captured in strips and joined.
        With beyond_viewport=False the clip must be on screen; Chrome then
        skips rendering the rest of the page.
        """
        self.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width": 0,
            "height": 0,
            "deviceScaleFactor": 1,
            "mobile": False
        })
        time.sleep(0.5)
        strips = []
        try:
            top, bottom = clip["y"], clip["y"] + clip["height"]
            while True:
                height = min(_MAX_CAPTURE_PX, bottom - top)
                data = self.driver.execute_cdp_cmd("Page.captureScreenshot", {
                    "format": "png",
                    "fromSurface": True,
                    "captureBeyondViewport": beyond_viewport,
                    "clip": dict(clip, y=top, height=height, scale=1)
                })
                strips.append(base64.b64decode(data["data"]))
                top += height
                if top >= bottom:
                    break
        finally:
            self.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})

        if len(strips) == 1:
            return strips[0]
        images = [Image.open(BytesIO(strip)) for strip in strips]
        joined = Image.new(images[0].mode, (images[0].width, sum(i.height for i in images)))
        y = 0
        for image in images:
            joined.paste(image, (0, y))
            y += image.height
        buf = BytesIO()
        # Fast compression: full level costs seconds on a 30k px page for a few % size
        joined.save(buf, format="PNG", compress_level=1)
        return buf.getvalue()

    def _capture_firefox_full_page(self) -> Image.Image:
        """Full page from Firefox, scaled to CSS px like the Chromium path."""
        image = Image.open(BytesIO(self.driver.get_full_page_screenshot_as_png()))
        page_w, _ = self._get_page_dimensions()
        # Only rescale on a real HiDPI ratio, not a 1 px rounding difference
        if page_w and abs(image.width - page_w) > 1:
            image = image.resize((page_w, round(image.height * page_w / image.width)))
        return image

    @staticmethod
    def _save_png(png_data: bytes, output_path):
        """Write PNG bytes as is when the target is .png, else convert with Pillow."""
        if str(output_path).lower().endswith(".png"):
            with open(output_path, "wb") as fh:
                fh.write(png_data)
        else:
            Image.open(BytesIO(png_data)).save(output_path)

    @staticmethod
    def _padded_box(rect, padding):
        """Element rect (x, y, w, h) to an integer box, same rounding as the old crop."""
        x, y, w, h = rect
        return (round(x) - padding, round(y) - padding,
                int(round(x) + w) + padding, int(round(y) + h) + padding)

    def _unsupported(self):
        raise NotImplementedError(
            "Selenium-Screenshot needs Chrome or Edge %d+ or Firefox; got %s"
            % (MIN_CHROMIUM_VERSION, type(self.driver).__name__))

    # --------------------------------------------------------------- public API

    def capture_full_page(self, output_path="screenshot.png", hide_selectors=None):
        if hide_selectors is None:
            hide_selectors = ["#mw-head", "#mw-panel", ".vector-sticky-header"]
        self.hide_elements(hide_selectors)
        self._scroll_to_bottom()
        # Back to the top so fixed/sticky elements render once, at the top
        self.driver.execute_script("window.scrollTo(0, 0);")

        if self._is_chromium():
            width, height = self._get_page_dimensions()
            png_data = self._capture_chromium({"x": 0, "y": 0, "width": width, "height": height})
            self._save_png(png_data, output_path)
        elif hasattr(self.driver, "get_full_page_screenshot_as_png"):
            self._capture_firefox_full_page().save(output_path)
        else:
            self._unsupported()

        print(f"[✓] Full-page screenshot saved to: {output_path}")

    def capture_element(self, element: WebElement, output_path="element.png", padding=0):
        """Capture a screenshot of a specific element, with optional padding."""
        # Ensure lazy content is loaded
        self.driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", element)
        time.sleep(self.scroll_pause)

        if self._is_chromium():
            *rect, in_view = self.driver.execute_script(_ELEMENT_IN_VIEW_JS, element, padding)
            if in_view:
                # Fast path: the element is on screen and nothing covers it
                left, top, right, bottom = self._padded_box(rect, padding)
                png_data = self._capture_chromium(
                    {"x": left, "y": top, "width": right - left, "height": bottom - top},
                    beyond_viewport=False)
                self._save_png(png_data, output_path)
                print(f"[✓] Element screenshot saved to: {output_path}")
                return

        # Back to the top so fixed/sticky elements sit at the page top, not over the element
        self.driver.execute_script("window.scrollTo(0, 0);")

        rect = self.driver.execute_script(_ELEMENT_RECT_JS, element)
        left, top, right, bottom = self._padded_box(rect, padding)
        out_w, out_h = right - left, bottom - top

        if self._is_chromium():
            page_w, page_h = self._get_page_dimensions()
            # Only ask Chrome for the part inside the page; padding outside it
            # is filled black, exactly like Pillow's crop used to do
            cl, ct = max(left, 0), max(top, 0)
            cr, cb = min(right, page_w), min(bottom, page_h)
            png_data = self._capture_chromium(
                {"x": cl, "y": ct, "width": max(cr - cl, 1), "height": max(cb - ct, 1)})
            if (cl, ct, cr, cb) == (left, top, right, bottom):
                self._save_png(png_data, output_path)
            else:
                part = Image.open(BytesIO(png_data))
                canvas = Image.new(part.mode, (out_w, out_h))
                canvas.paste(part, (cl - left, ct - top))
                canvas.save(output_path)
        elif hasattr(self.driver, "get_full_page_screenshot_as_png"):
            image = self._capture_firefox_full_page()
            image.crop((left, top, right, bottom)).save(output_path)
        else:
            self._unsupported()

        print(f"[✓] Element screenshot saved to: {output_path}")
