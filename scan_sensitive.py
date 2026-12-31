#!/usr/bin/env python3
"""敏感信息扫描（交付前必跑）：网段/门牌号/token/真实路径，URL 剥离后扫 32hex。"""
import os
import re
import sys

SKIP_DIRS = {".git", "__pycache__", "node_modules", "shots_src"}
# 渲染脚本里的家目录替换规则本身会命中 realpath 模式，属于自模式表
SELF_FILES = {"scan_sensitive.py", "make_shots.py"}
TEXT_EXT = {".py", ".md", ".json", ".sh", ".html", ".txt", ".yml", ".yaml"}

def main():
    root = os.path.dirname(os.path.abspath(__file__))
    # 扫描器/文章QA自身的模式表含敏感串字面量（用于检测别人），跳过不自扫
    # make_shots.py 的家目录脱敏替换规则也属自模式表
    SELF_FILES = {"scan_sensitive.py", "qa_article.py", "make_shots.py"}
    issues = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if fn in SELF_FILES:
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in TEXT_EXT:
                continue
            try:
                txt = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            # 剥 URL 再扫（SHA 锚/CDN URL 是公开信息不是 token）
            text = re.sub(r"https?://\S+", "", txt)
            for name, pat in [
                ("net-172.16", r"172\.16[\.\d ]"),
                ("net-172.18", r"172\.18[\.\d ]"),
                ("door-10.92", r"10\.92[ \.]"),
                ("realpath", re.escape(os.path.expanduser("~"))),
                ("pw-aixdr", r"Aixdr#2026"),
                ("pw-appmobsf", r"Appmobsf#2026"),
                ("bridge-id", r"br-[0-9a-f]{12}"),
            ]:
                hits = re.findall(pat, text)
                if hits:
                    print("HIT %s in %s: %d" % (name, os.path.relpath(p, root), len(hits)))
                    issues += 1
            for m in re.finditer(r"\b[0-9a-f]{32}\b", text):
                frag = m.group(0)
                # EICAR 串里没有 32hex；gitee token fixture 用显眼合成串，真 token 前缀已在 URL 里剥掉
                print("HEX32 %s in %s (check manually)" % (frag[:8], os.path.relpath(p, root)))
                issues += 1
    print("TOTAL ISSUES: %d" % issues)
    return 1 if issues else 0

if __name__ == "__main__":
    sys.exit(main())
