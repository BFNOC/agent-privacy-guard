"""Local CPU tests with synthetic data. No model service or real secrets."""
import io
import sys
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from PIL import Image

base = Path(__file__).resolve().parent
root = base.parent
launcher = Path(sys.argv[1]) if len(sys.argv) == 2 else root / "privacy"
text = (base / "prompt.txt").read_text()
text += "地区：中国广东省深圳市南山区\n"
text += "API_KEY=" + "sk-" + "proj-" + "A1b2C3d4" * 4 + "\n"
png = (base / "sample.png").read_bytes()
rects = json.loads((base / "rects.json").read_text())
sample = Image.open(io.BytesIO(png)).convert("RGB")

def run(*args, src=b"", ok=True):
    start = time.monotonic()
    if args[0] in ("text", "image") and "--profile" not in args:
        args = (*args, "--profile", "full")
    result = subprocess.run([str(launcher), "--mode", "once", *args], input=src, capture_output=True,
                            cwd=root, timeout=170)
    assert (result.returncode == 0) == ok, (args, result.returncode, result.stderr[:180])
    if not ok:
        assert not result.stdout
    return result.stdout, time.monotonic()-start

def validate(img, covered):
    assert not img.info.get("Comment") and img.format == "PNG" and img.size == sample.size
    pixels = img.convert("RGB")
    for field, box in rects.items():
        patch = pixels.crop(tuple(box))
        if field == "neutral" and not covered:
            assert patch.tobytes() == sample.crop(tuple(box)).tobytes()
        else:
            assert patch.getextrema() == ((0,0), (0,0), (0,0)), field

def as_bytes(img, fmt):
    b=io.BytesIO()
    img.save(b,format=fmt)
    return b.getvalue()

raw, t = run("text", "--no-words",src=text.encode())
s = raw.decode()
for marker in ("{{PHONE_", "{{EMAIL_", "{{API_KEY_", "{{PERSON_", "{{ADDRESS_"):
    assert marker in s
assert all(term not in s for term in ("晨风小学", "晨风北校区", "林示例", "广东", "深圳", "南山"))
print(f"PASS text with AstrLink + rules ({t:.2f}s). School, campus, repeated name and address hidden without dictionary.",flush=True)
for raw, expected in (
    ("我在朝阳中学上学。", "我在{{SCHOOL}}上学。"),
    ("大兴", "{{REGION}}"),
    ("来自大兴", "来自{{REGION}}"),
    ("我是大兴人", "我是{{REGION}}人"),
    ("大兴的天气怎么样", "{{REGION}}的天气怎么样"),
    ("姓名：大兴", "姓名：{{PERSON}}"),
):
    out = run("text", "--no-words", src=raw.encode())[0].decode()
    assert re.sub(r"\{\{([A-Z]+)_[a-z2-7]{8}\}\}", r"{{\1}}", out) == expected, (raw, out)
print("PASS school boundaries and district vs. person labels with AstrLink", flush=True)
# Only the model finds addresses, so the Go tests cannot cover this category.
raw = "地址：幸福路88号3单元502室".encode()
assert run("text", "--no-words", src=raw)[0] != raw
assert run("text", "--no-words", "--profile", "full", "--unmask", "address", src=raw)[0] == raw
print("PASS address category follows its own switch", flush=True)
s = run("text","-w",base/"terms.txt",src=text.encode())[0].decode()
for term in ("星灯市","晨风小学","晨风北校区","林示例","13800000000","dummy-qa92@training-sample.dev","sk-proj-A1b2"):
    assert term not in s
assert "test@example.test" in s and "把程序计时器从 30 秒改成 60 秒。" in s
print("PASS custom terms, ordinary sentence unchanged. Observed: .test email is exempt.",flush=True)
with tempfile.TemporaryDirectory() as td:
    tmp=Path(td)
    dest=tmp/"out.png"
    run("image","--no-words","-o",dest,src=png)
    validate(Image.open(dest),False)
    dest.unlink()
    print("PASS without dictionary, school, campus, teacher, phone and email masked",flush=True)
    run("image","--no-words","--profile","region","--mask","phone","-o",dest,src=png)
    rgb=Image.open(dest).convert("RGB")
    assert rgb.crop(rects["phone"]).getextrema()==((0,0),(0,0),(0,0))
    for field in ("email","teacher","neutral"):
        assert rgb.crop(rects[field]).tobytes()==sample.crop(rects[field]).tobytes()
    dest.unlink()
    print("PASS region profile with phone masking preserves the teacher and email pixels",flush=True)
    marker=tmp/"collision.txt"
    marker.write_text("TERM\n")
    assert run("text","-w",marker,src=b"TERM")[0].startswith(b"{{TERM_")
    marker.write_text("DUMMY-QA92\n")
    run("image","--require-all","-w",marker,"-o",dest,src=png)
    dest.unlink()
    print("PASS label collision and case-insensitive OCR dictionary",flush=True)
    for mode in ("image","cover"):
        words = ["-w", base/"terms.txt", "--require-all"] if mode=="image" else []
        out,t=run(mode, *words, "-o",dest,src=png)
        assert not out and b"synthetic-private-marker" not in dest.read_bytes()
        validate(Image.open(dest),mode=="cover")
        assert dest.stat().st_mode & 0o777 == 0o600
        print(f"PASS {mode} PNG ({t:.2f}s). 5 private boxes fully black, neutral crop checked, metadata removed.",flush=True)
        saved=dest.read_bytes()
        run(mode,"-o",dest,src=png,ok=False)
        assert saved==dest.read_bytes()
        dest.unlink()
    _,t=run("image","-w",base/"terms.txt","-o",dest,src=as_bytes(sample,"JPEG"))
    rgb=Image.open(dest).convert("RGB")
    for field,box in rects.items():
        if field!="neutral":assert rgb.crop(tuple(box)).getextrema()==((0,0),(0,0),(0,0)),field
    dest.unlink()
    print(f"PASS JPEG -> PNG ({t:.2f}s), same five regions.",flush=True)
    for data in [b"\xff\x00",b"",(b"a"*65537)]:
        run("text","--no-words",src=data,ok=False)
    run("text","-w",tmp/"missing",src=b"hello",ok=False)
    for data in [b"not an image",png[:400],as_bytes(Image.new("RGB",(180,100),"white"),"PNG"),as_bytes(sample.crop((36,295,1035,630)),"PNG")]:
        run("image","--no-words","-o",dest,src=data,ok=False)
        assert not dest.exists()
    missing = tmp/"unrecognized.txt"
    missing.write_text("晨风北校区\n海棠测试校区\n", encoding="utf8")
    run("image","--require-all","-w",missing,"-o",dest,src=png,ok=False)
    assert not dest.exists()
    print("PASS strict mode blocks partial dictionary coverage.",flush=True)
    assert (base/"sample.png").read_bytes()==png
    print("PASS refused overwrite, missing words, bad UTF-8, oversized text, corrupt, blank and unmatched images. No outputs created.",flush=True)
