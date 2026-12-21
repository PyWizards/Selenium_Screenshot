"""Real-browser tests on local pages (no internet). Skipped when a browser can't start."""
from pathlib import Path

import pytest
from PIL import Image
from selenium import webdriver

from Screenshot import Screenshot

PAGES = Path(__file__).parent / "pages"
VIEW_W, VIEW_H = 1280, 800


def _chrome():
    o = webdriver.ChromeOptions()
    o.add_argument("--headless=new")
    o.add_argument("--hide-scrollbars")
    o.add_argument(f"--window-size={VIEW_W},{VIEW_H}")
    return webdriver.Chrome(options=o)


def _firefox():
    o = webdriver.FirefoxOptions()
    o.add_argument("-headless")
    d = webdriver.Firefox(options=o)
    d.set_window_size(VIEW_W, VIEW_H)
    return d


@pytest.fixture(scope="module", params=["chrome", "firefox"])
def driver(request):
    try:
        d = _chrome() if request.param == "chrome" else _firefox()
    except Exception as exc:  # browser not installed on this machine
        pytest.skip(f"{request.param} not available: {exc}")
    yield d
    d.quit()


def _open(driver, name):
    driver.get((PAGES / name).as_uri())
    return Screenshot(driver, scroll_pause=0.3)


def _inner(driver):
    return driver.execute_script("return [document.documentElement.clientWidth, window.innerHeight]")


def _page(driver):
    return driver.execute_script(
        "return [Math.max(document.body.scrollWidth, document.documentElement.scrollWidth),"
        " Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)]")


def _close(a, b, tol=3):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def test_tall_page_full_height(driver, tmp_path):
    ss = _open(driver, "tall.html")
    out = tmp_path / "tall.png"
    ss.capture_full_page(str(out), hide_selectors=[])
    img = Image.open(out).convert("RGB")
    assert _close(img.size, _page(driver))
    assert img.height >= 12000
    # last band is still drawn (not blank/cut): hsl(345,70%,40%) is a red-ish colour
    r, g, b = img.getpixel((10, img.height - 10))
    assert r > 100 and g < 80


def test_vh_banner_not_stretched(driver, tmp_path):
    ss = _open(driver, "vh_banner.html")
    _, inner_h = _inner(driver)
    out = tmp_path / "vh.png"
    ss.capture_full_page(str(out), hide_selectors=[])
    img = Image.open(out).convert("RGB")
    # banner is exactly one viewport tall; just below it is the grey section, not more red
    assert img.getpixel((10, inner_h - 20)) == (200, 0, 0)
    assert img.getpixel((10, inner_h + 40)) != (200, 0, 0)
    assert _close(img.size, _page(driver))


def test_fixed_header_drawn_once_and_hidden_selector(driver, tmp_path):
    ss = _open(driver, "sticky.html")
    out = tmp_path / "sticky.png"
    ss.capture_full_page(str(out), hide_selectors=["#cookie"])
    img = Image.open(out).convert("RGB")
    assert img.getpixel((5, 5)) == (0, 0, 200)               # fixed header at top
    blue_rows = sum(1 for y in range(0, img.height, 4) if img.getpixel((5, y)) == (0, 0, 200))
    assert blue_rows * 4 <= 100                             # ~80px tall, appears once
    assert img.getpixel((5, img.height - 5)) != (255, 204, 0)  # cookie banner hidden


def test_lazy_content_loaded(driver, tmp_path):
    ss = _open(driver, "lazy.html")
    out = tmp_path / "lazy.png"
    ss.capture_full_page(str(out), hide_selectors=[])
    items = driver.execute_script("return document.querySelectorAll('.item').length")
    assert items == 15
    img = Image.open(out).convert("RGB")
    assert img.height >= 15 * 400
    assert img.getpixel((5, img.height - 50)) == (0, 150, 150)  # last item "image" loaded


def test_element_in_middle_of_long_page(driver, tmp_path):
    ss = _open(driver, "element.html")
    el = driver.find_element("css selector", "#middle")
    out = tmp_path / "middle.png"
    ss.capture_element(el, str(out), padding=10)
    img = Image.open(out).convert("RGB")
    size = el.size
    assert _close(img.size, (size["width"] + 20, size["height"] + 20), tol=2)
    assert img.getpixel((img.width // 2, img.height // 2)) == (120, 0, 160)
    assert img.getpixel((2, 2)) == (255, 255, 255)  # padding shows the white page around it


def test_element_padding_past_page_edge(driver, tmp_path):
    ss = _open(driver, "element.html")
    el = driver.find_element("css selector", "#corner")
    out = tmp_path / "corner.png"
    ss.capture_element(el, str(out), padding=15)
    img = Image.open(out).convert("RGB")
    assert _close(img.size, (200 + 30, 120 + 30), tol=2)
    assert img.getpixel((2, 2)) == (0, 0, 0)             # outside the page: black, as before
    assert img.getpixel((40, 40)) == (255, 140, 0)       # the box itself
