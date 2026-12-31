#!/usr/bin/env python3
"""发布后图源校验 + 敏感信息扫描通用脚本（每篇公众号文章复用）。
用法：python3 qa_article.py <article.html> <repo_user/repo_name> [gitee_user/repo_name]
功能：
  1. HTML 标签配对扫描（div/section/p/table/tr/td/h1-4）
  2. 微信样式存活规则：;; 双分号 / 87% 卡片计数 / 显式 text-align 计数
  3. 图源校验：CDN 图逐张 GET 验 200/206 + image/*，且全部带完整 SHA 锚
  4. 敏感信息扫描：公司网段/门牌号/token（URL 剥离后扫 32hex）
"""
import re
import subprocess
import sys

def fetch(url):
    r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code} %{content_type}",
                        "-m", "25", "-r", "0-256", url], capture_output=True, text=True)
    return r.stdout.strip()

def main():
    path = sys.argv[1]
    with open(path, encoding="utf-8") as f:
        html = f.read()
    issues = 0

    # 1) 标签配对
    for tag in ["div", "section", "p", "table", "tr", "td", "h1", "h2", "h3", "h4"]:
        opens = len(re.findall(r"<%s(\s|>)" % tag, html))
        closes = len(re.findall(r"</%s>" % tag, html))
        if opens != closes:
            print("TAG-IMBALANCE: <%s> open=%d close=%d" % (tag, opens, closes))
            issues += 1
    paras = len(re.findall(r"<p(\s|>)", html))
    sections = len(re.findall(r"<section(\s|>)", html))

    # 2) 微信存活规则
    dd = html.count(";;")
    if dd:
        print("DOUBLE-SEMICOLON: %d" % dd)
        issues += 1
    w87 = len(re.findall(r"width:\s*87%", html))
    align = len(re.findall(r"text-align\s*:", html))
    imgs = re.findall(r'<img[^>]+src="([^"]+)"', html)
    cdn = [u for u in imgs if u.startswith("http")]
    local = [u for u in imgs if not u.startswith("http")]

    # 3) 图源校验
    sha_anchors = 0
    for u in cdn:
        ok_code = False
        code, ct = "", ""
        for _ in range(5):
            res = fetch(u)
            m = re.match(r"(\d+) (.+)", res)
            if m:
                code, ct = m.group(1), m.group(2)
                if code in ("200", "206") and ct.startswith("image/"):
                    ok_code = True
                    break
            time_sleep = 4
            import time
            time.sleep(time_sleep)
        if "@%s" % "" in u or re.search(r"@[0-9a-f]{40}/", u):
            sha_anchors += 1
        if not ok_code:
            print("IMG-FAIL: %s -> %s %s" % (u[:100], code, ct))
            issues += 1
        if not re.search(r"@[0-9a-f]{40}/", u):
            print("IMG-NO-SHA: %s" % u[:100])
            issues += 1

    # 4) 敏感信息（先剥 URL 再扫）
    text = re.sub(r"https?://\S+", "", html)
    pats = {
        "corp-net-172.16": r"172\.16[\.\d ]",
        "corp-net-172.18": r"172\.18[\.\d ]",
        "door-10.92": r"10\.92[ \.]",
        "webui-172-28": r"172\.28\.",
    }
    for name, pat in pats.items():
        hits = re.findall(pat, text)
        if hits:
            print("SENSITIVE-%s: %d hits %s" % (name, len(hits), hits[:5]))
            issues += 1
    hexes = re.findall(r"\b[0-9a-f]{32,40}\b", text)
    if hexes:
        print("HEX-LIKE-TOKEN:", hexes[:5])
        issues += 1
    real_names = ["/Users/len", "Aixdr#2026", "Appmobsf#2026"]
    for rn in real_names:
        if rn in text:
            print("REAL-PATH/SECRET: %s" % rn)
            issues += 1

    print("---")
    print("p=%d sections=%d images: cdn=%d local=%d shaAnchored=%d w87=%d alignDecl=%d ;;=%d"
          % (paras, sections, len(cdn), len(local), sha_anchors, w87, align, dd))
    print("TOTAL ISSUES: %d" % issues)
    sys.exit(1 if issues else 0)

if __name__ == "__main__":
    main()
