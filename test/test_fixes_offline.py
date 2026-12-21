"""Offline regression tests: fake drivers record calls, no browser needed."""
import base64
from io import BytesIO

import pytest
from PIL import Image
from selenium.webdriver.remote.webelement import WebElement

from Screenshot import Screenshot

PAGE_W, PAGE_H = 40, 30


def _png(w=PAGE_W, h=PAGE_H, color="white"):
    buf = BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


class FakeChrome:
    """Records scripts and CDP calls like a Chromium driver."""

    def __init__(self, fail_capture=False, rect=(1, 1, 10, 10), layout=(PAGE_W, PAGE_H), in_view=False):
        self.scripts = []
        self.cdp = []
        self.fail_capture = fail_capture
        self.rect = list(rect)
        self.layout = layout  # None: old Chrome without cssContentSize
        self.in_view = in_view  # element on screen with nothing over it

    def execute_script(self, script, *args):
        self.scripts.append((script, args))
        if "getComputedStyle" in script:
            return self.rect + [self.in_view]
        if "getBoundingClientRect" in script:
            return self.rect
        if "scrollWidth" in script:
            return [PAGE_W, PAGE_H]
        if "scrollHeight" in script:
            return PAGE_H
        return None

    def execute_cdp_cmd(self, cmd, params):
        self.cdp.append((cmd, params))
        if cmd == "Page.captureScreenshot":
            if self.fail_capture:
                raise RuntimeError("capture failed")
            clip = params["clip"]
            return {"data": base64.b64encode(_png(int(clip["width"]), int(clip["height"]))).decode()}
        if cmd == "Page.getLayoutMetrics" and self.layout:
            return {"cssContentSize": {"x": 0, "y": 0,
                                       "width": self.layout[0], "height": self.layout[1]}}
        return {}

    def cdp_names(self):
        return [c for c, _ in self.cdp]


class FakeFirefox:
    """Firefox driver: no CDP, has its own full-page screenshot."""

    def __init__(self, image_scale=1):
        self.scripts = []
        self.image_scale = image_scale

    def execute_script(self, script, *args):
        self.scripts.append((script, args))
        if "getBoundingClientRect" in script:
            return [5, 5, 10, 10]
        if "scrollWidth" in script:
            return [PAGE_W, PAGE_H]
        if "scrollHeight" in script:
            return PAGE_H
        return None

    def get_full_page_screenshot_as_png(self):
        return _png(PAGE_W * self.image_scale, PAGE_H * self.image_scale, "red")


class FakeElement(WebElement):
    def __init__(self):
        pass


# ------------------------------------------------------------- hide_elements

@pytest.mark.parametrize("selector", [
    '[data-role="ad"]',
    "a[title='it\\'s here']",
    '.a"); document.title="pwned',
])
def test_hide_elements_passes_selector_as_argument(selector):
    d = FakeChrome()
    Screenshot(d, scroll_pause=0).hide_elements([selector])
    script, args = d.scripts[0]
    assert args == ([selector], [])
    assert selector not in script


def test_hide_elements_uses_one_call_for_all_items():
    d = FakeChrome()
    el = FakeElement()
    Screenshot(d, scroll_pause=0).hide_elements(["#a", ".b", el, 123])
    assert len(d.scripts) == 1
    assert d.scripts[0][1] == (["#a", ".b"], [el])


def test_hide_elements_accepts_generator():
    d = FakeChrome()
    Screenshot(d, scroll_pause=0).hide_elements(s for s in ["#a"])
    assert d.scripts[0][1] == (["#a"], [])


def test_hide_elements_nothing_to_do():
    d = FakeChrome()
    Screenshot(d, scroll_pause=0).hide_elements([])
    Screenshot(d, scroll_pause=0).hide_elements([123])
    assert d.scripts == []


# ---------------------------------------------------------- capture_full_page

def test_full_page_does_not_resize_viewport(tmp_path):
    d = FakeChrome()
    Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    override = dict(d.cdp)["Emulation.setDeviceMetricsOverride"]
    assert override["width"] == 0 and override["height"] == 0
    assert override["deviceScaleFactor"] == 1
    shot = dict(d.cdp)["Page.captureScreenshot"]
    assert shot["captureBeyondViewport"] is True
    assert shot["clip"] == {"x": 0, "y": 0, "width": PAGE_W, "height": PAGE_H, "scale": 1}


def test_full_page_size_from_layout_metrics(tmp_path):
    d = FakeChrome(layout=(50.2, 60.7))
    Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    clip = dict(d.cdp)["Page.captureScreenshot"]["clip"]
    assert (clip["width"], clip["height"]) == (51, 61)  # rounded up, nothing cut off
    assert not any("scrollWidth" in s for s, _ in d.scripts)


def test_old_chrome_without_css_content_size_is_rejected(tmp_path):
    d = FakeChrome(layout=None)
    with pytest.raises(NotImplementedError, match="Chrome or Edge 100"):
        Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    assert "Page.captureScreenshot" not in d.cdp_names()


def test_full_page_taller_than_chrome_limit_is_captured_in_strips(tmp_path):
    d = FakeChrome(layout=(PAGE_W, 40000))
    out = tmp_path / "a.png"
    Screenshot(d, scroll_pause=0).capture_full_page(str(out), hide_selectors=[])
    clips = [p["clip"] for c, p in d.cdp if c == "Page.captureScreenshot"]
    assert [(c["y"], c["height"]) for c in clips] == [(0, 16384), (16384, 16384), (32768, 7232)]
    assert Image.open(out).size == (PAGE_W, 40000)
    # one override around all strips, cleared once at the end
    assert d.cdp_names().count("Emulation.setDeviceMetricsOverride") == 1
    assert d.cdp_names()[-1] == "Emulation.clearDeviceMetricsOverride"


def test_full_page_at_chrome_limit_is_one_capture(tmp_path):
    d = FakeChrome(layout=(PAGE_W, 16384))
    Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    assert d.cdp_names().count("Page.captureScreenshot") == 1


def test_full_page_scrolls_back_to_top_before_capture(tmp_path):
    d = FakeChrome()
    Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    scripts = [s for s, _ in d.scripts]
    assert "window.scrollTo(0, 0);" in scripts


def test_full_page_clears_override(tmp_path):
    d = FakeChrome()
    Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    assert d.cdp_names()[-1] == "Emulation.clearDeviceMetricsOverride"


def test_full_page_clears_override_when_capture_fails(tmp_path):
    d = FakeChrome(fail_capture=True)
    with pytest.raises(RuntimeError):
        Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    assert d.cdp_names()[-1] == "Emulation.clearDeviceMetricsOverride"


def test_full_page_png_written_without_reencoding(tmp_path):
    d = FakeChrome()
    out = tmp_path / "a.png"
    Screenshot(d, scroll_pause=0).capture_full_page(str(out), hide_selectors=[])
    assert out.read_bytes() == _png()


def test_full_page_other_format_still_converted(tmp_path):
    d = FakeChrome()
    out = tmp_path / "a.jpg"
    Screenshot(d, scroll_pause=0).capture_full_page(str(out), hide_selectors=[])
    assert Image.open(out).format == "JPEG"


def test_full_page_default_hide_selectors_still_applied(tmp_path):
    d = FakeChrome()
    Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"))
    assert d.scripts[0][1] == (["#mw-head", "#mw-panel", ".vector-sticky-header"], [])


def test_full_page_firefox(tmp_path):
    d = FakeFirefox()
    out = tmp_path / "ff.png"
    Screenshot(d, scroll_pause=0).capture_full_page(str(out), hide_selectors=[])
    assert Image.open(out).size == (PAGE_W, PAGE_H)


def test_full_page_firefox_hidpi_scaled_to_css_px(tmp_path):
    d = FakeFirefox(image_scale=2)
    out = tmp_path / "ff.png"
    Screenshot(d, scroll_pause=0).capture_full_page(str(out), hide_selectors=[])
    assert Image.open(out).size == (PAGE_W, PAGE_H)


def test_unsupported_driver_raises_clear_error(tmp_path):
    class Other:
        def execute_script(self, script, *args):
            return [PAGE_W, PAGE_H] if "scrollWidth" in script else PAGE_H

    with pytest.raises(NotImplementedError):
        Screenshot(Other(), scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])


# ------------------------------------------------------------ capture_element

def test_element_clip_matches_element_box(tmp_path):
    d = FakeChrome(rect=(3.4, 7.6, 10, 5))
    out = tmp_path / "e.png"
    Screenshot(d, scroll_pause=0).capture_element(FakeElement(), str(out), padding=2)
    clip = dict(d.cdp)["Page.captureScreenshot"]["clip"]
    # same rounding as the old location/size crop: left=round(x)-pad, right=int(round(x)+w)+pad
    assert clip == {"x": 1, "y": 6, "width": 14, "height": 9, "scale": 1}
    assert Image.open(out).size == (14, 9)


def test_element_padding_outside_page_is_black(tmp_path):
    d = FakeChrome(rect=(0, 0, 10, 10))
    out = tmp_path / "e.png"
    Screenshot(d, scroll_pause=0).capture_element(FakeElement(), str(out), padding=5)
    img = Image.open(out).convert("RGB")
    assert img.size == (20, 20)
    assert img.getpixel((0, 0)) == (0, 0, 0)       # outside page -> black, like the old crop
    assert img.getpixel((10, 10)) == (255, 255, 255)  # inside page -> captured pixels
    clip = dict(d.cdp)["Page.captureScreenshot"]["clip"]
    assert clip == {"x": 0, "y": 0, "width": 15, "height": 15, "scale": 1}


def test_element_on_screen_uses_fast_viewport_capture(tmp_path):
    d = FakeChrome(rect=(3.4, 7.6, 10, 5), in_view=True)
    out = tmp_path / "e.png"
    Screenshot(d, scroll_pause=0).capture_element(FakeElement(), str(out), padding=2)
    shot = dict(d.cdp)["Page.captureScreenshot"]
    assert shot["captureBeyondViewport"] is False
    check = [args for s, args in d.scripts if "getComputedStyle" in s]
    assert check and check[0][1] == 2  # padding reaches the on-screen check
    assert shot["clip"] == {"x": 1, "y": 6, "width": 14, "height": 9, "scale": 1}
    assert "window.scrollTo(0, 0);" not in [s for s, _ in d.scripts]  # stays on the element
    assert d.cdp_names()[-1] == "Emulation.clearDeviceMetricsOverride"
    assert Image.open(out).size == (14, 9)


def test_element_covered_or_off_screen_uses_full_render(tmp_path):
    d = FakeChrome(in_view=False)
    Screenshot(d, scroll_pause=0).capture_element(FakeElement(), str(tmp_path / "e.png"))
    assert dict(d.cdp)["Page.captureScreenshot"]["captureBeyondViewport"] is True
    assert "window.scrollTo(0, 0);" in [s for s, _ in d.scripts]


def test_element_clears_override(tmp_path):
    d = FakeChrome()
    Screenshot(d, scroll_pause=0).capture_element(FakeElement(), str(tmp_path / "e.png"))
    assert d.cdp_names()[-1] == "Emulation.clearDeviceMetricsOverride"


def test_element_firefox_crops_and_handles_hidpi(tmp_path):
    d = FakeFirefox(image_scale=2)
    out = tmp_path / "e.png"
    Screenshot(d, scroll_pause=0).capture_element(FakeElement(), str(out), padding=1)
    assert Image.open(out).size == (12, 12)


def test_firefox_with_cdp_stub_uses_firefox_path(tmp_path):
    """Newer Selenium gives Firefox an execute_cdp_cmd that only raises."""
    class NewFirefox(FakeFirefox):
        capabilities = {"browserName": "firefox"}

        def execute_cdp_cmd(self, cmd, params):
            raise RuntimeError("CDP support for Firefox has been removed.")

    d = NewFirefox()
    Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "ff.png"), hide_selectors=[])
    Screenshot(d, scroll_pause=0).capture_element(FakeElement(), str(tmp_path / "e.png"))
    assert Image.open(tmp_path / "ff.png").size == (PAGE_W, PAGE_H)
