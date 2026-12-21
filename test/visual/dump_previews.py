"""Print small JPEG previews of the comparison sheets into the build log as
base64, so they can be reviewed where artifact downloads aren't available."""
import base64
import sys
import textwrap
from io import BytesIO
from pathlib import Path

from PIL import Image

out = Path(sys.argv[1] if len(sys.argv) > 1 else "visual-out")
for p in sorted(out.glob("compare__*.png")):
    img = Image.open(p).convert("RGB")
    scale = min(1.0, 1800 / img.height, 1400 / img.width)
    img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=80)
    print(f"===BEGIN {p.stem}.jpg===")
    print("\n".join(textwrap.wrap(base64.b64encode(buf.getvalue()).decode(), 1000)))
    print("===END===")
