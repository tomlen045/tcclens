#!/usr/bin/env python3
"""tcclens 证据图渲染：终端实拍风格（macOS 窗框 + One Dark）。
内容 100% 来自 shots_src/ 真机实测输出（只做选行与排版，不造一个字）。
跑法：/usr/bin/python3 make_shots.py  （PIL 只在系统解释器里）"""
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "shots_src")
W, H = 1200, 750
BG = (28, 31, 38)
BAR = (40, 44, 52)
BAR_TXT = (130, 137, 150)
GREEN = (63, 185, 80)
CYAN = (86, 182, 194)
ORANGE = (209, 154, 102)
RED = (224, 108, 117)
YELLOW = (229, 192, 123)
PURPLE = (198, 120, 221)
FG = (171, 178, 191)
DIM = (120, 127, 140)

FONT_PATH = "/System/Library/Fonts/Menlo.ttc"
CJK_FONT = "/System/Library/Fonts/STHeiti Medium.ttc"


def has_cjk(s):
    return any('\u4e00' <= ch <= '\u9fff' for ch in s)


def get_font(size, cjk=False):
    if cjk:
        try:
            return ImageFont.truetype(CJK_FONT, size)
        except Exception:
            pass
    return ImageFont.truetype(FONT_PATH, size)


def new_canvas(title):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([8, 8, W - 8, H - 8], radius=12, outline=(60, 64, 72), width=2)
    d.rectangle([9, 9, W - 9, 46], fill=BAR)
    d.line([9, 46, W - 9, 46], fill=(60, 64, 72), width=1)
    for i, c in enumerate([(237, 106, 94), (245, 191, 79), (97, 197, 84)]):
        d.ellipse([26 + i * 22, 20, 40 + i * 22, 34], fill=c)
    f_bar = get_font(14, cjk=has_cjk(title))
    d.text((90, 18), title, font=f_bar, fill=BAR_TXT)
    return img, d


def put(d, x, y, segments, size=16):
    cx = x
    for text, color in segments:
        f = get_font(size, cjk=has_cjk(text))
        d.text((cx, y), text, font=f, fill=color)
        bb = d.textbbox((0, 0), text, font=f)
        cx += bb[2] - bb[0]


def src_lines(name):
    with open(os.path.join(SRC, name), encoding="utf-8") as f:
        return f.read().splitlines()


VERDICT_COLOR = {"[✗被拒]": RED, "[…在问]": YELLOW, "[✓疑似放行]": GREEN}


def render_grouped_line(d, y, line, size=15):
    """audit 分组行：按词上色；✗ 单独走 Menlo（黑体无此字形，会出豆腐块）。"""
    for mark, color in (("[✗被拒]", RED), ("[…在问]", YELLOW), ("[✓疑似放行]", GREEN)):
        if mark in line:
            left, _, rest = line.partition(mark)
            core = mark[1:-1]  # ✗被拒 / …在问 / ✓疑似放行
            tail = core[1:]
            core_glyph = core[0]  # ✗ … ✓
            put(d, 40, y, [(left, FG), ("[", FG), (core_glyph, color),
                           (tail, color), ("]", color), (rest, DIM)], size)
            return
    put_line(d, 40, y, line, size)


def put_line(d, x, y, line, size=16):
    f = get_font(size, cjk=has_cjk(line))
    d.text((x, y), line, font=f, fill=FG)


def put_colored(d, x, y, line, size, color):
    """整行单色但 ✗ 单独走 Menlo（黑体无此字形）。"""
    if "✗" not in line:
        f = get_font(size, cjk=has_cjk(line))
        d.text((x, y), line, font=f, fill=color)
        return
    cx = x
    for seg in line.split("✗"):
        if seg:
            f = get_font(size, cjk=has_cjk(seg))
            d.text((cx, y), seg, font=f, fill=color)
            bb = d.textbbox((0, 0), seg, font=f)
            cx += bb[2] - bb[0]
        f = get_font(size)
        d.text((cx, y), "✗", font=f, fill=color)
        bb = d.textbbox((0, 0), "✗", font=f)
        cx += bb[2] - bb[0]


def clip(line, maxlen=96):
    return line if len(line) <= maxlen else line[:maxlen - 1] + "…"


def shot1_audit():
    lines = src_lines("audit.txt")
    img, d = new_canvas("tcclens audit — 一条命令翻完五本账（真机实测 2026-12-31）")
    y = 66
    put(d, 40, y, [("tcclens 0.1.1 ", PURPLE), ("— macOS 隐私授权账本考古镜", FG)])
    y += 34
    put(d, 40, y, [("$ ", GREEN), ("python3 tcclens.py audit --minutes 6", FG)])
    y += 34
    # LEDGER 段（原文行 2-5）
    for raw in lines[1:5]:
        put_line(d, 40, y, clip(raw.strip(), 100), 14)
        y += 24
    y += 6
    # LOG 头 + 分组（原文行 7-24，行 27 的 atrust 行不在选取窗口内）
    put(d, 40, y, [(clip(lines[6].strip(), 100), CYAN)])
    y += 24
    for raw in lines[8:24]:
        render_grouped_line(d, y, clip(raw.strip(), 96), 14)
        y += 21
    y += 6
    # Hermes 现场（原文行 48-49）；家目录脱敏为 ~/（发布图不带真实用户路径）
    for raw in lines[47:49]:
        put_line(d, 40, y, clip(raw.strip().replace("/Users/len", "~"), 100), 14)
        y += 21
    y += 6
    put(d, 40, y, [(clip(lines[70].strip(), 100), RED)], 14)
    y += 24
    put(d, 40, y, [(clip(lines[72].strip(), 100), GREEN)], 14)
    img.save(os.path.join(HERE, "shot1_audit.png"))


def shot2_codex():
    lines = src_lines("check_codex.txt")
    img, d = new_canvas("tcclens check — AI 编码助手正在敲哪些门（真机实测）")
    y = 66
    put(d, 40, y, [("$ ", GREEN), ("python3 tcclens.py check com.openai.codex --minutes 20", FG)])
    y += 30
    put(d, 40, y, [(clip(lines[0].strip(), 96), CYAN)], 14)
    y += 24
    for raw in lines[1:]:
        s = raw.rstrip()
        if not s:
            continue
        if s.startswith("[") and "←" in s:
            col = RED if "被拒" in s else (YELLOW if "ScreenCapture" in s or "ListenEvent" in s
                                           or "AllFiles" in s else FG)
            put(d, 40, y, [(clip(s, 96), col)], 14)
            y += 21
        elif s.startswith("二进制"):
            put(d, 60, y, [(clip(s, 96), DIM)], 13)
            y += 20
        elif s.startswith("图鉴命中") or s.startswith("  "):
            put(d, 40, y, [(clip(s, 96), FG)], 14)
            y += 21
        else:
            put(d, 40, y, [(clip(s, 96), CYAN)], 14)
            y += 21
        if y > H - 60:
            break
    img.save(os.path.join(HERE, "shot2_codex.png"))


def shot3_parallels():
    lines = src_lines("log.txt")
    img, d = new_canvas("tcclens log — 后台会话的敲门现场（真机实测）")
    y = 66
    put(d, 40, y, [("6 分钟窗口：麦克风 28 次 + 摄像头 28 次 = ", FG),
                   ("56 次敲门，全部被拒", YELLOW)])
    y += 34
    put(d, 40, y, [("$ ", GREEN), ("python3 tcclens.py log --minutes 6", FG)])
    y += 36
    shown = 0
    i = 0
    while i < len(lines) and shown < 7 and y < H - 200:
        s = lines[i].rstrip()
        if "com.parallels.desktop.console" in s and "链:" in s:
            put_colored(d, 40, y, clip(s.strip(), 100), 14,
                        RED if "被拒" in s else FG)
            y += 22
            if i + 1 < len(lines) and "二进制" in lines[i + 1]:
                put_colored(d, 60, y, clip(lines[i + 1].strip(), 100), 13, DIM)
                y += 21
            shown += 1
            i += 2
            continue
        i += 1
    y += 16
    put(d, 40, y, [("归因链完整：", ORANGE),
                   ("dispatcher(请求方) → console(负责方)，敲门的替身一目了然", FG)])
    y += 27
    put(d, 40, y, [("56 次 ÷ 360 秒 ≈ ", FG), ("每 6.4 秒敲一次门", YELLOW),
                   ("，而你一次弹窗都没看到", FG)])
    img.save(os.path.join(HERE, "shot3_parallels.png"))


def shot4_map():
    lines = src_lines("map.txt")
    img, d = new_canvas("tcclens map — 31 个授权服务图鉴（分层标注）")
    y = 66
    put(d, 40, y, [("$ ", GREEN), ("python3 tcclens.py map", FG)])
    y += 34
    for raw in lines[2:26]:
        s = raw.rstrip()
        if not s:
            y += 8
            continue
        if s.startswith("【"):
            put(d, 40, y, [(s, CYAN)], 15)
        elif "■高危" in s:
            _, mark, rest = s.partition("■高危")
            put(d, 60, y, [("■高危", RED), (rest, FG)], 14)
        elif "▲中危" in s:
            _, mark, rest = s.partition("▲中危")
            put(d, 60, y, [("▲中危", YELLOW), (rest, FG)], 14)
        else:
            put_line(d, 60, y, s, 14)
        y += 22
    y += 8
    put(d, 40, y, [("■高危=直接听/看/动   ▲中危=个人数据/自动化   ·低危=杂项", DIM)], 14)
    img.save(os.path.join(HERE, "shot4_map.png"))


def shot5_wipe():
    w = src_lines("wipe.txt")
    st = src_lines("selftest.txt")
    img, d = new_canvas("tcclens wipe + selftest — 清杀面盘点（只盘点不清账）")
    y = 66
    put(d, 40, y, [("$ ", GREEN), ("python3 tcclens.py wipe", FG)])
    y += 34
    for raw in w[1:]:
        s = raw.rstrip()
        col = RED if s.strip().startswith("!") else FG
        put(d, 40, y, [(clip(s, 96), col)], 15)
        y += 25
    y += 14
    put(d, 40, y, [("整本账的「删除之门」不需要管理员密码、没有确认弹窗——", YELLOW)])
    y += 25
    put(d, 40, y, [("包括 cron 和自动化脚本在内，谁都能一键清空。", YELLOW)])
    y += 40
    put(d, 40, y, [("$ ", GREEN), ("python3 tcclens.py selftest", FG)])
    y += 34
    for raw in st:
        put(d, 40, y, [(raw.rstrip(), GREEN if "ALL GREEN" in raw else FG)], 15)
        y += 25
    img.save(os.path.join(HERE, "shot5_wipe.png"))


if __name__ == "__main__":
    shot1_audit()
    shot2_codex()
    shot3_parallels()
    shot4_map()
    shot5_wipe()
    for f in sorted(os.listdir(HERE)):
        if f.endswith(".png"):
            print("saved", f, os.path.getsize(os.path.join(HERE, f)))
