"""Optional synthetic OCR regression. Requires Noto Sans CJK SC and Pillow."""
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageFont, ImageDraw

launcher = Path(__file__).resolve().parents[1] / "privacy"
im = Image.new("RGB", (850, 410), "white")
draw = ImageDraw.Draw(im)
font = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 34, index=2)
samples = ("中国广东省深圳市南山区", "北京 上海 重庆 天津", "广东 深圳", "账户 密码 验证码", "星期三  语文")
boxes = []
for i, sample in enumerate(samples):
    pos = (50, 30 + 75*i)
    draw.text(pos, sample, fill="black", font=font, anchor="lt")
    boxes.append(draw.textbbox(pos, sample, font=font, anchor="lt"))
with tempfile.TemporaryDirectory() as tmp:
    src, dest = Path(tmp)/"src.png", Path(tmp)/"dest.png"
    im.save(src)
    subprocess.run([launcher, "image", "--mode", "once", "--no-words", "-i", src, "-o", dest],
                   check=True, timeout=180)
    out = Image.open(dest).convert("RGB")
    for box in boxes[:3]:
        assert out.crop(box).getextrema() == ((0, 0),) * 3
    for box in boxes[3:]:
        assert out.crop(box).tobytes() == im.crop(box).tobytes()
print("PASS Chinese regions and cities covered, UI words and school subjects unchanged")
