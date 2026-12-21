"""Offline regression tests: a fake driver records calls, no browser needed."""
import base64
from io import BytesIO

import pytest
from PIL import Image
from selenium.webdriver.remote.webelement import WebElement

from Screenshot import Screenshot


def _png():
    buf = BytesIO()
    Image.new("RGB", (40, 30), "white").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


class FakeDriver:
    def __init__(self, fail_capture=False):
        self.scripts = []
        self.cdp = []
        self.fail_capture = fail_capture

    def execute_script(self, script, *args):
        self.scripts.append((script, args))
        if "scrollHeight" in script or "scrollWidth" in script:
            return 30
        return None

    def execute_cdp_cmd(self, cmd, params):
        self.cdp.append(cmd)
        if cmd == "Page.captureScreenshot":
            if self.fail_capture:
                raise RuntimeError("capture failed")
            return {"data": _png()}
        return {}


class FakeElement(WebElement):
    def __init__(self):
        pass

    location_once_scrolled_into_view = {"x": 1, "y": 1}
    size = {"width": 10, "height": 10}


@pytest.mark.parametrize("selector", [
    '[data-role="ad"]',
    "a[title='it\\'s here']",
    '.a"); document.title="pwned',
])
def test_hide_elements_passes_selector_as_argument(selector):
    d = FakeDriver()
    Screenshot(d, scroll_pause=0).hide_elements([selector])
    script, args = d.scripts[0]
    assert args == (selector,)
    assert selector not in script


def test_full_page_clears_override(tmp_path):
    d = FakeDriver()
    Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    assert d.cdp[-1] == "Emulation.clearDeviceMetricsOverride"


def test_full_page_clears_override_when_capture_fails(tmp_path):
    d = FakeDriver(fail_capture=True)
    with pytest.raises(RuntimeError):
        Screenshot(d, scroll_pause=0).capture_full_page(str(tmp_path / "a.png"), hide_selectors=[])
    assert d.cdp[-1] == "Emulation.clearDeviceMetricsOverride"


def test_element_clears_override(tmp_path):
    d = FakeDriver()
    Screenshot(d, scroll_pause=0).capture_element(FakeElement(), str(tmp_path / "e.png"))
    assert d.cdp[-1] == "Emulation.clearDeviceMetricsOverride"
