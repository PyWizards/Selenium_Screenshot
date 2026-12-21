[![forthebadge made-with-python](http://ForTheBadge.com/images/badges/made-with-python.svg)](https://www.python.org/)

**Selenium Screenshot:**

[![Open Source Love svg1](https://badges.frapsoft.com/os/v1/open-source.svg?v=103)](https://github.com/ellerbrock/open-source-badges/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Downloads](https://static.pepy.tech/personalized-badge/selenium-screenshot?period=total&units=none&left_color=yellowgreen&right_color=blue&left_text=Downloads)](https://pepy.tech/project/selenium-screenshot)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![PyPI version](https://badge.fury.io/py/Selenium-Screenshot.svg)](https://badge.fury.io/py/Selenium-Screenshot)
![Python package](https://github.com/sam4u3/Selenium_Screenshot/workflows/Python%20package/badge.svg)


The Selenium Screenshot is used to clip Html pages and elements using Selenium.

**Installation:**

`pip install Selenium-Screenshot`

This package supports Python 3.10+ and works with:

- Chrome or Edge 100 or newer
- Firefox (current release)

Older Chrome and Edge versions are not supported and raise `NotImplementedError`.
Remote (Selenium Grid) drivers are not supported yet.

**How to Use:**

**For Full Page Screenshot:**

```python
from selenium import webdriver
from Screenshot import Screenshot

driver = webdriver.Chrome()
driver.get("https://en.wikipedia.org/wiki/Python")

ss = Screenshot(driver)

# Example: hide sticky header + specific table
table_to_hide = driver.find_element("css selector", "#p-search")

ss.capture_full_page(
    output_path="python_wiki.png",
    hide_selectors=[".vector-sticky-header", "#mw-head", table_to_hide]  # mix of CSS + WebElement
)

driver.quit()
```

**For Html Element Clipping:**

````python
from selenium import webdriver
from Screenshot import Screenshot

driver = webdriver.Chrome()
driver.get("https://en.wikipedia.org/wiki/Python")

ss = Screenshot(driver)

# Capture a specific box (e.g., infobox)
content_only = driver.find_element("css selector", "#mw-content-text")
ss.capture_element(content_only, "content_only.png")

driver.quit()

````

**Notes:**

- Pages taller than 16384 px are captured in strips and joined, because Chrome
  repeats the image from the top past that height. Very tall pages take longer.
- A fixed or sticky header may appear again where two strips join. Hide it with
  `hide_selectors` if it does.

**Benchmarks:**

Time for one `capture_full_page` or `capture_element` call, page already loaded.
Measured on an Apple M1 MacBook Air (8 GB), macOS 27, headless Chrome 159 and
Firefox 162, window 1280x800, Selenium 4.55, December 2026.

| Operation | Page | Output (px) | Chrome | Firefox |
|---|---|---|---|---|
| Full page | Plain page, 12000 px tall | 1280x12000 | 1.4 s | 1.0 s |
| Full page | 100vh banner | 1280x3233 | 1.3 s | 0.7 s |
| Full page | Sticky header, cookie bar hidden | 1280x6960 | 1.3 s | 0.8 s |
| Full page | Lazy-loaded content | 1280x6640 | 2.3 s | 1.8 s |
| Full page | Wikipedia article, 30814 px (2 strips in Chrome) | 1280x30814 | 28.8 s | 2.2 s |
| Element | Box in the middle of a page, 10 px padding | 440x290 | 0.9 s | 0.4 s |
| Element | Box in a corner, padding past the page edge | 230x150 | 0.9 s | 0.4 s |
| Element | Wikipedia infobox, taller than the window | 319x1156 | 13.5 s | 1.2 s |
| Element | Wikipedia logo, fits in the window | 306x162 | 0.9 s | 1.1 s |

What the times include:

- Chrome waits a fixed 0.5 s after pinning the scale factor, and every capture
  waits `scroll_pause` (default 0.3 s) after scrolling. Small captures can't
  go below about 0.8 s in Chrome.
- On a heavy page like Wikipedia, each Chrome capture that renders beyond the
  window takes about 13 s, whatever its size. Pages over 16384 px need two or
  more of them. Firefox doesn't have this cost.
- An element that fits in the window with nothing fixed over it is captured
  from the visible screen in Chrome, without rendering the rest of the page.
  On Wikipedia that is 0.9 s for the logo against 13.5 s for the infobox.

To reproduce, run `python -m test.visual.compare visual-out`. It saves every
capture and a `results.md` table like the one above.

**Troubleshooting:**

*Firefox closes at once with `Process ... unexpectedly closed with status 1`*

If geckodriver's log shows `Could not find profile folder.`, your Firefox
can't read the temporary profile geckodriver made. On macOS 27 this happened
with Firefox 155 and was fixed by updating to Firefox 162. Update Firefox first.

If updating doesn't help, put the profile in a folder Firefox can read:

```python
from selenium import webdriver
from selenium.webdriver.firefox.service import Service

service = Service(service_args=["--profile-root", "/path/to/writable/folder"])
driver = webdriver.Firefox(service=service)
```

To see geckodriver's log, pass `Service(log_output="gecko.log", service_args=["--log", "debug"])`.

**Contact Information:**

[Email:py.wizard.org@gmail.com](mailto::py.wizard.org@gmail.com)

**Donation:**

If you have found my software to be of any use to you, do consider helping me pay my internet bills. This would encourage me to maintain and create more projects.

<a href="https://www.paypal.me/sam4u3" target="_blank"><img src="https://raw.githubusercontent.com/aha999/DonateButtons/master/Paypal.png" alt="Donate via PayPal" title="Donate via PayPal" /></a>
