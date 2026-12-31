#!/usr/bin/env python3
"""tcclens 封面 900x383：左金竖条+栏目标签+双行钩子+右侧 564 硬指标+底部信息。
跑法：/usr/bin/python3 make_cover_tcclens.py；出图必须 vision 验字。"""
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.expanduser("~/Desktop/tcclens_cover_900x383.png")
W, H = 900, 383

BG_A = (13, 17, 29)
BG_B = (24, 14, 44)
GOLD = (240, 180, 41)
WHITE = (240, 244, 248)
GRAY = (150, 158, 170)
GREEN = (63, 185, 80)

CJK = "/System/Library/Fonts/STHeiti Medium.ttc"
MENLO = "/System/Library/Fonts/Menlo.ttc"


def font(path, size):
    return ImageFont.truetype(path, size)


img = Image.new("RGB", (W, H))
d = ImageDraw.Draw(img)
# 渐变底
for y in range(H):
    t = y / H
    d.line([(0, y), (W, y)], fill=tuple(int(BG_A[i] + (BG_B[i] - BG_A[i]) * t) for i in range(3)))
# 稀疏星点
import random
random.seed(20261231)
for _ in range(46):
    x, y = random.randint(0, W - 1), random.randint(0, H - 1)
    if 60 < y < 330:
        continue
    d.point((x, y), fill=(90, 96, 120))

# 左金竖条
d.rectangle([26, 40, 32, 343], fill=GOLD)

# 栏目标签
d.text((52, 44), "自研第 28 件 · macOS 隐私考古镜", font=font(CJK, 15), fill=GOLD)

# 双行主钩子
d.text((52, 86), "谁在偷敲你 Mac 的", font=font(CJK, 42), fill=WHITE)
d.text((52, 146), "麦克风和摄像头？", font=font(CJK, 42), fill=WHITE)

# 副标
d.text((52, 226), "TCCLens 授权账本考古镜 · 账本/现场/清杀面", font=font(CJK, 17), fill=GRAY)
d.text((52, 258), "一条命令翻完五本账", font=font(CJK, 17), fill=GRAY)

# 底部两行信息（重点行黑衬底）
d.rectangle([26, 306, 640, 336], fill=(6, 8, 14))
d.text((52, 312), "真机实录：6 分钟 564 次敲门，弹窗一次都没弹", font=font(CJK, 17), fill=GOLD)
d.text((52, 348), "tcclens · 零依赖单文件 · 隐私授权谁在申请谁被拒一眼看清", font=font(CJK, 14), fill=GRAY)

# 右侧数据区
d.text((712, 92), "564", font=font(MENLO, 76), fill=GOLD)
d.text((842, 128), "次", font=font(CJK, 24), fill=GOLD)
d.text((716, 186), "6 分钟敲门实录", font=font(CJK, 17), fill=WHITE)
d.text((716, 220), "后台会话 · 全部被拒", font=font(CJK, 14), fill=GRAY)
d.text((716, 268), "selftest 27/27", font=font(MENLO, 16), fill=GREEN)

img.save(OUT)
print("saved", OUT)
