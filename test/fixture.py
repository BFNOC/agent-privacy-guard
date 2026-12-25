"""Only fictional data. No screenshots or personal details from user files."""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

base = Path(__file__).resolve().parent
fontdir = Path("/usr/share/fonts/opentype/noto")
img = Image.new("RGB", (1080, 716), "#f0f4f5")
draw = ImageDraw.Draw(img)
rects = {}
def label(x, y, text, size=23, bold=False, fg="#203946", key=None):
    font = ImageFont.truetype(str(fontdir / ("NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc")), size, index=2)
    draw.text((x, y), text, font=font, fill=fg, anchor="lt")
    if key:
        rects[key] = draw.textbbox((x, y), text, font=font, anchor="lt")

draw.rectangle((0,0,1080,110),fill="#123e47")
label(46,25,"星灯市晨风小学",36,True,"#ffffff","school")
label(48,75,"晨风北校区",20,False,"#dbeae7","campus")
label(784,44,"课表预览   /   模拟数据",22,False,"#dbeae7")
draw.rounded_rectangle((35,132,1045,258),radius=16,fill="#ffffff")
label(60,155,"任课教师：林示例",24,True,key="teacher")
label(502,155,"联系电话：13800000000",24,key="phone")
label(60,208,"邮箱：dummy-qa92@training-sample.dev",21,key="email")
label(773,206,"四年级   ·   二班",22,True,"#007b70")
draw.rounded_rectangle((35,280,1045,638),radius=16,fill="#ffffff")
draw.rounded_rectangle((35,280,1045,350),radius=16,fill="#d6eae7")
for i,row in enumerate([
    ["节次","星期一","星期二","星期三","星期四","星期五"],
    ["第一节","数学","语文","数学","英语","语文"],
    ["第二节","语文","音乐","体育","语文","英语"],
    ["第三节","美术","数学","语文","数学","科学"],
    ["第四节","英语","体育","音乐","科学","数学"]
]):
    if i>1:draw.line((56,280+i*71,1024,280+i*71),fill="#e0e7e8",width=2)
    for j,txt in enumerate(row):
        label(81+j*168,304+i*71,txt,21,i==0 or j==0,"#146554" if i==0 else "#263c43",
               "neutral" if i==2 and j==2 else None)
label(48,664,"本图仅用于离线测试，全部资料均为虚构。",19,False,"#526472")
meta=PngInfo()
meta.add_text("Comment","synthetic-private-marker")
img.save(base/"sample.png",pnginfo=meta)
(base/"rects.json").write_text(json.dumps(rects,indent=2)+"\n")
