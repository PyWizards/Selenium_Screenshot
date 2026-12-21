"""Old vs new screenshot comparison. Run: python -m test.visual.compare OUT_DIR

Saves each capture as PNG, a side-by-side preview per case, and results.md
with sizes and timings. Chrome runs old and new; Firefox runs new only
(the old code did not support Firefox).
"""
import json
import sys
import time
import traceback
from pathlib import Path

from PIL import Image, ImageDraw
from selenium import webdriver

from Screenshot import Screenshot
from test.visual.legacy import LegacyScreenshot

PAGES = Path(__file__).resolve().parent.parent / "pages"
WIKI = "https://en.wikipedia.org/wiki/Python_(programming_language)"
VIEW_W, VIEW_H = 1280, 800

# name, url, kind, hide selectors or element selector, padding
CASES = [
    ("tall", (PAGES / "tall.html").as_uri(), "full", [], 0),
    ("vh_banner", (PAGES / "vh_banner.html").as_uri(), "full", [], 0),
    ("sticky", (PAGES / "sticky.html").as_uri(), "full", ["#cookie"], 0),
    ("lazy", (PAGES / "lazy.html").as_uri(), "full", [], 0),
    ("element_middle", (PAGES / "element.html").as_uri(), "element", "#middle", 10),
    ("element_corner", (PAGES / "element.html").as_uri(), "element", "#corner", 15),
    ("wikipedia_full", WIKI, "full", [".vector-sticky-header", "#mw-head"], 0),
    ("wikipedia_infobox", WIKI, "element", ".infobox", 5),
]


def chrome():
    o = webdriver.ChromeOptions()
    o.add_argument("--headless=new")
    o.add_argument("--hide-scrollbars")
    o.add_argument(f"--window-size={VIEW_W},{VIEW_H}")
    return webdriver.Chrome(options=o)


def firefox():
    o = webdriver.FirefoxOptions()
    o.add_argument("-headless")
    d = webdriver.Firefox(options=o)
    d.set_window_size(VIEW_W, VIEW_H)
    return d


def run(driver, cls, case, out_png):
    name, url, kind, arg, pad = case
    driver.get(url)
    time.sleep(1)
    ss = cls(driver, scroll_pause=0.3)
    t = time.perf_counter()
    if kind == "full":
        ss.capture_full_page(str(out_png), hide_selectors=arg)
    else:
        ss.capture_element(driver.find_element("css selector", arg), str(out_png), padding=pad)
    return round(time.perf_counter() - t, 2)


def preview(paths_labels, out, max_h=1600):
    imgs = [(Image.open(p).convert("RGB"), label) for p, label in paths_labels if p.exists()]
    if not imgs:
        return
    scale = min(1.0, max_h / max(i.height for i, _ in imgs))
    thumbs = [(i.resize((max(1, int(i.width * scale)), max(1, int(i.height * scale)))), lab) for i, lab in imgs]
    gap, head = 20, 30
    w = sum(t.width for t, _ in thumbs) + gap * (len(thumbs) + 1)
    h = max(t.height for t, _ in thumbs) + head + gap
    sheet = Image.new("RGB", (w, h), (60, 60, 60))
    d = ImageDraw.Draw(sheet)
    x = gap
    for t, lab in thumbs:
        d.text((x, 8), lab, fill=(255, 255, 255))
        sheet.paste(t, (x, head))
        x += t.width + gap
    sheet.save(out)


def main(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    results = []
    runs = [("chrome", "old", chrome, LegacyScreenshot),
            ("chrome", "new", chrome, Screenshot),
            ("firefox", "new", firefox, Screenshot)]
    for browser, version, factory, cls in runs:
        try:
            driver = factory()
        except Exception as exc:
            results.append({"browser": browser, "version": version, "case": "*", "error": "start failed: " + str(exc).splitlines()[0][:200]})
            continue
        try:
            for case in CASES:
                png = out / f"{case[0]}__{browser}_{version}.png"
                row = {"browser": browser, "version": version, "case": case[0]}
                try:
                    row["seconds"] = run(driver, cls, case, png)
                    row["size"] = list(Image.open(png).size)
                    row["bytes"] = png.stat().st_size
                except Exception as exc:
                    row["error"] = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}"
                    traceback.print_exc()
                results.append(row)
        finally:
            driver.quit()

    for case in CASES:
        name = case[0]
        preview([(out / f"{name}__chrome_old.png", "Chrome OLD"),
                 (out / f"{name}__chrome_new.png", "Chrome NEW"),
                 (out / f"{name}__firefox_new.png", "Firefox NEW")],
                out / f"compare__{name}.png")

    (out / "results.json").write_text(json.dumps(results, indent=2))
    lines = ["| case | browser | version | size | seconds | error |", "|---|---|---|---|---|---|"]
    for r in results:
        size = "x".join(map(str, r.get("size", []))) or "-"
        lines.append(f"| {r['case']} | {r['browser']} | {r['version']} | {size} | {r.get('seconds', '-')} | {r.get('error', '')} |")
    (out / "results.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "visual-out")
