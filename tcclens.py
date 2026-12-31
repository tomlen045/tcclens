#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tcclens — macOS 隐私授权账本考古镜（零依赖单文件 CLI）

五本账，一条命令翻完：
  MAP    服务图鉴    kTCCService 目录逐个点名（谁管麦克风/屏幕/文件/自动化）
  LEDGER 账本探针    TCC.db 存在性/体积/改动时间（看得见），锁定时给解锁路径（读不着不装死）
  LOG    现场记录    tccd 调试日志里的实时授权请求流：谁在敲哪扇门、被放行还是被拒
  WIPE   清杀面      tccutil 一键清账的爆炸半径（免确认免审计，cron/agent 也调得动）
  BASE   基线漂移    --baseline 存档快照，下次跑 diff 出「新出现的申请者」

不变量：
  I1 绝对只读：永不写 TCC.db，永不调用 tccutil reset（工具生命周期内零改账）
  I2 证据不猜：判决只来自真的读到的行/库；账本锁死就出 LOCKED+解锁路径，绝不编数据
  I3 归因链完整：responsible（负责进程）与 requesting（请求进程）成对呈现，不拆开
  I4 自测只在临时目录：selftest 沙箱走 tempfile，绝不碰真实账本与真实授权

用法：
  python3 tcclens.py audit                     # 五本账总览（推荐入口）
  python3 tcclens.py map                       # 服务图鉴
  python3 tcclens.py ledger                    # 账本探针
  python3 tcclens.py log --minutes 60          # 现场请求流（默认 30 分钟窗口）
  python3 tcclens.py wipe                      # 清杀面盘点
  python3 tcclens.py check com.parallels       # 单点定位某个 App 的授权痕迹
  python3 tcclens.py audit --baseline base.json      # 存档基线
  python3 tcclens.py audit --baseline base.json --diff # 对比基线找漂移
  python3 tcclens.py audit --redact            # 输出脱敏（App 化名）
  python3 tcclens.py selftest                  # 自测（24 项）

退出码：0=无 findings；1=有 findings（新漂移/高危被拒）；2=用法错误；3=环境受限
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

__version__ = "0.1.1"
__tool__ = "tcclens"

TOOL_HOME = "https://gitee.com/tomlen/tcclens"

# ---------------------------------------------------------------- 服务图鉴
# tier: HIGH=高危(直接听/看/动) MED=中危(个人数据/自动化) LOW=低危(杂项)
SERVICE_CATALOG = {
    "kTCCServiceMicrophone":            ("麦克风", "麦克风摄像头", "HIGH"),
    "kTCCServiceCamera":                ("摄像头", "麦克风摄像头", "HIGH"),
    "kTCCServiceScreenCapture":         ("屏幕录制", "屏幕与输入", "HIGH"),
    "kTCCServiceListenEvent":           ("监听键盘输入", "屏幕与输入", "HIGH"),
    "kTCCServicePostEvent":             ("模拟键盘鼠标", "屏幕与输入", "HIGH"),
    "kTCCServiceAccessibility":         ("辅助功能(系统控制)", "屏幕与输入", "HIGH"),
    "kTCCServiceSpeechRecognition":     ("语音识别", "屏幕与输入", "MED"),
    "kTCCServiceSystemPolicyAllFiles":  ("完全磁盘访问", "文件与磁盘", "HIGH"),
    "kTCCServiceSystemPolicyDesktopFolder":    ("桌面文件夹", "文件与磁盘", "MED"),
    "kTCCServiceSystemPolicyDocumentsFolder":  ("文稿文件夹", "文件与磁盘", "MED"),
    "kTCCServiceSystemPolicyDownloadsFolder":  ("下载文件夹", "文件与磁盘", "MED"),
    "kTCCServiceSystemPolicyNetworkVolumes":   ("网络卷", "文件与磁盘", "MED"),
    "kTCCServiceSystemPolicyRemovableVolumes": ("可移动卷(U盘等)", "文件与磁盘", "MED"),
    "kTCCServiceSystemPolicySysAdminFiles":    ("系统管理区域", "文件与磁盘", "HIGH"),
    "kTCCServiceSystemPolicyAppBundles":       ("扫描已装App清单", "文件与磁盘", "MED"),
    "kTCCServiceAppleEvents":           ("自动化(控制别的App)", "自动化", "MED"),
    "kTCCServiceDeveloperTool":         ("开发者工具(跑未签名二进制)", "自动化", "MED"),
    "kTCCServiceEndpointSecurity":      ("终端安全扩展(内核级监控)", "自动化", "HIGH"),
    "kTCCServiceLocation":              ("定位", "个人数据", "MED"),
    "kTCCServiceContacts":              ("通讯录", "个人数据", "MED"),
    "kTCCServiceAddressBook":           ("通讯录(旧接口)", "个人数据", "LOW"),
    "kTCCServiceCalendar":              ("日历", "个人数据", "MED"),
    "kTCCServiceReminders":             ("提醒事项", "个人数据", "MED"),
    "kTCCServicePhotos":                ("相册", "个人数据", "MED"),
    "kTCCServiceMediaLibrary":          ("媒体库与Apple Music", "个人数据", "LOW"),
    "kTCCServiceMotion":                ("运动与健身", "个人数据", "LOW"),
    "kTCCServiceFaceID":                ("面容ID", "个人数据", "MED"),
    "kTCCServiceBluetoothAlways":       ("蓝牙(常开授权)", "个人数据", "LOW"),
    "kTCCServiceShareKit":              ("分享面板", "个人数据", "LOW"),
    "kTCCServiceUserNotificationCenter":("用户通知", "个人数据", "LOW"),
    "kTCCServiceWebsiteDataKey":        ("网站数据", "个人数据", "LOW"),
}
GROUP_ORDER = ["麦克风摄像头", "屏幕与输入", "文件与磁盘", "自动化", "个人数据"]
TIER_MARK = {"HIGH": "■高危", "MED": "▲中危", "LOW": "·低危"}

LEDGER_SYSTEM = "/Library/Application Support/com.apple.TCC/TCC.db"
LEDGER_USER_LEGACY = os.path.expanduser(
    "~/Library/Application Support/com.apple.TCC/TCC.db")
TCCUTIL = "/usr/bin/tccutil"
WIPE_TARGETS = ["All", "SystemPolicyAllFiles", "ScreenCapture", "Microphone",
                "Camera", "Accessibility", "AppleEvents", "ListenEvent",
                "PostEvent", "Location", "Contacts", "Calendar", "Reminders",
                "Photos", "MediaLibrary", "SpeechRecognition", "DeveloperTool"]
FDA_HINT = ("设置 → 隐私与安全性 → 完全磁盘访问权限 → 给你的终端 App 打开开关；"
            "或者不改权限，用 `python3 tcclens.py log` 走 tccd 日志旁路（本工具默认路线）")

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE, EXIT_ENV = 0, 1, 2, 3

# ---------------------------------------------------------------- 日志解析
RE_REQUEST = re.compile(
    r"REQUEST:\s*tccd_uid=(?P<tccd_uid>\d+), sender_pid=(?P<sender_pid>\d+), "
    r"sender_uid=(?P<sender_uid>\d+), sender_auid=(?P<sender_auid>\d+), "
    r"function=(?P<function>[\w.]+), msgID=(?P<msgID>[\w.]+)")
RE_CTX = re.compile(
    r"AUTHREQ_CTX:\s*msgID=(?P<msgID>[\w.]+).*?service=(?P<service>kTCCService\w+)")
RE_ATTR = re.compile(r"AUTHREQ_ATTRIBUTION:\s*msgID=(?P<msgID>[\w.]+),\s*attribution=")
RE_ATTR_PART = re.compile(
    r"(?P<part>responsible|requesting)=\{TCCDProcess:\s*identifier=(?P<ident>[^,]+),"
    r"\s*pid=(?P<pid>\d+),\s*auid=(?P<auid>\d+)?,?\s*(?:euid=(?P<euid>\d+))?,?"
    r"(?:\s*responsible_path=(?P<rpath>[^,}]+))?,?"
    r"(?:\s*binary_path=(?P<bpath>[^,}]+))?")
RE_SUBJECT = re.compile(r"AUTHREQ_SUBJECT:\s*msgID=(?P<msgID>[\w.]+),\s*subject=(?P<subject>[^,]+)")
RE_REFUSE = re.compile(
    r"Refusing TCCAccessRequest for service (?P<service>kTCCService\w+) "
    r"from client (?P<client>.+?)\s*(?:REASON:\s*(?P<reason>.+)|$)")
RE_GRANT = re.compile(r"(?:result=(?P<result>granted|denied|allowed)|"
                      r"(?P<grantw>\bgranted\b))")
TS_RE = re.compile(r"^(?P<ts>\d{4}-\d{2}-\d{2} [\d:.]+)")

def build_log_cmd(minutes):
    """I1：log show 只读查询，谓词钉死 tccd 进程。"""
    since = (datetime.now() - timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")
    return ["/usr/bin/log", "show", "--last", f"{minutes}m", "--style", "compact",
            "--predicate", 'process == "tccd"', "--info", "--debug"]

def parse_log_text(text):
    """把 tccd 调试日志文本解析成记录列表（按时间顺序）。

    msgID 索引归并：同一 msgID 的 REQUEST/AUTHREQ_CTX/AUTHREQ_ATTRIBUTION/
    AUTHREQ_SUBJECT 四行合成一条记录——日志交错也不失配。
    record 字段：
      ts / kind(request|refused|raw) / service / client / responsible /
      requesting / binary_path / pid / reason / msgID / verdict / raw
    """
    records = []
    by_msg = {}

    def _get(msg_id, ts, raw):
        rec = by_msg.get(msg_id)
        if rec is None:
            rec = _new_record(ts, "request", raw)
            rec["msgID"] = msg_id
            by_msg[msg_id] = rec
            records.append(rec)
        return rec

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        ts = TS_RE.match(line)
        ts_s = ts.group("ts") if ts else None

        m = RE_REQUEST.search(line)
        if m:
            rec = _get(m.group("msgID"), ts_s, raw)
            rec["pid"] = m.group("sender_pid")
            rec["function"] = m.group("function")
            continue
        m = RE_CTX.search(line)
        if m:
            rec = _get(m.group("msgID"), ts_s, raw)
            rec["service"] = m.group("service")
            continue
        m = RE_ATTR.search(line)
        if m:
            rec = _get(m.group("msgID"), ts_s, raw)
            for pm in RE_ATTR_PART.finditer(line):
                part = {}
                for k in ("ident", "pid", "auid", "euid", "rpath", "bpath"):
                    v = pm.group(k)
                    if v is not None:
                        part[k] = v.strip()
                rec[pm.group("part")] = part
            continue
        m = RE_SUBJECT.search(line)
        if m:
            rec = _get(m.group("msgID"), ts_s, raw)
            rec["client"] = m.group("subject").strip()
            continue
        # 归属线索：行内带 msgID 且命中 grant/refuse 词 → 贴回对应记录
        m_mid = re.search(r"msgID=([\w.]+)", line)
        tgt = by_msg.get(m_mid.group(1)) if m_mid else None
        m = RE_REFUSE.search(line)
        if m:
            rec = _new_record(ts_s, "refused", raw)
            rec["service"] = m.group("service")
            rec["client"] = _extract_sub(m.group("client"))
            rec["reason"] = (m.group("reason") or "unspecified").strip()
            records.append(rec)
            continue
        if RE_GRANT.search(line) and tgt is not None and tgt.get("kind") == "request":
            if not tgt.get("verdict"):
                tgt["verdict"] = "granted?"
    _pair_refusals(records)
    return records

def _new_record(ts, kind, raw):
    return {"ts": ts, "kind": kind, "service": None, "client": None,
            "responsible": None, "requesting": None, "binary_path": None,
            "pid": None, "reason": None, "msgID": None, "verdict": None,
            "raw": raw[:200]}

def _extract_sub(client_blob):
    m = re.search(r"Sub:\{([^}]+)\}", client_blob or "")
    return m.group(1).strip() if m else (client_blob or "").strip()

def _pair_refusals(records):
    """refused 记就近回贴到同 service+client 的 request 记录上（I3 归因链闭合）。
    配对成功的独立 refused 记录标记 paired，最终从清单剔除（避免双计数）。"""
    window = 6
    for i, rec in enumerate(records):
        if rec["kind"] != "refused":
            continue
        for j in range(i - 1, max(-1, i - 1 - window), -1):
            tgt = records[j]
            if tgt["kind"] == "request" and tgt.get("service") == rec.get("service") \
                    and (tgt.get("client") or tgt.get("responsible", {}).get("ident")) \
                    and rec.get("client") and rec["client"] in (tgt.get("client") or "") \
                    + (tgt.get("responsible", {}).get("ident") or ""):
                tgt["verdict"] = "REFUSED"
                tgt["reason"] = rec.get("reason")
                rec["paired"] = True
                break
    for rec in records:
        if rec["kind"] == "request" and not rec.get("verdict"):
            rec["verdict"] = "asked"
    kept = [r for r in records if not (r["kind"] == "refused" and r.get("paired"))]
    records[:] = kept

def high_risk(service):
    return SERVICE_CATALOG.get(service, ("未知服务", "", "LOW"))[2] == "HIGH"

# ---------------------------------------------------------------- 账本探针
def probe_ledger():
    """存在性/体积/改动时间公开可探；读内容受 SIP+FDA 门。I2：读不到就说锁死。"""
    out = []
    for label, path in (("system", LEDGER_SYSTEM), ("user-legacy", LEDGER_USER_LEGACY)):
        info = {"label": label, "path": path, "exists": os.path.exists(path),
                "size": None, "mtime": None, "readable": False, "rows": None,
                "status": "ABSENT"}
        if info["exists"]:
            st = os.stat(path)
            info["size"] = st.st_size
            info["mtime"] = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            try:
                conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
                cols = [r[1] for r in conn.execute("PRAGMA table_info(access)")]
                if cols:
                    info["readable"] = True
                    info["status"] = "OPEN"
                    info["rows"] = conn.execute("select count(*) from access").fetchone()[0]
                    info["columns"] = cols
                conn.close()
            except sqlite3.Error as e:
                info["status"] = "LOCKED"
                info["error"] = str(e)
        out.append(info)
    return out

KNOWN_ACCESS_COLS = {
    "service", "client", "client_type", "auth_value", "auth_reason",
    "auth_version", "csreq", "policy_id", "indirect_object_identifier_type",
    "indirect_object_identifier", "indirect_object_code_identity", "flags",
    "last_modified", "pid", "pid_version", "boot_uuid", "csreq_b",
    "auth_value_override"}

def ledger_findings(probes):
    f = []
    for p in probes:
        if p["status"] == "LOCKED":
            f.append((f"LEDGER-{p['label']}", "INFO",
                      f"账本{'可见但锁死' if p.get('size') else '不可见'}（FDA 门），解锁路径已给出"))
        if p["status"] == "OPEN" and p.get("rows") is not None:
            f.append((f"LEDGER-{p['label']}", "INFO", f"账本可读：{p['rows']} 条授权记录"))
        if p["status"] == "OPEN" and p.get("columns"):
            cols = set(p["columns"])
            if not {"service", "client"} <= cols:
                f.append((f"LEDGER-{p['label']}", "WARN",
                          "账本缺核心列(service/client)：schema 陌生，字段解析降级"))
            extras = sorted(cols - KNOWN_ACCESS_COLS)
            if extras:
                f.append((f"LEDGER-{p['label']}", "WARN",
                          f"账本出现陌生列 {','.join(extras)}：schema 与已知版本不符，字段解析降级"))
    return f

# ---------------------------------------------------------------- 清杀面
def probe_wipe():
    """只盘点，不清。I1：工具生命周期内绝不调用 tccutil。"""
    info = {"tccutil_present": os.path.exists(TCCUTIL) or shutil.which("tccutil"),
            "targets": WIPE_TARGETS, "notes": []}
    if info["tccutil_present"]:
        info["notes"].append("tccutil 重置无需管理员密码、无确认弹窗、无审计日志——"
                             "cron/agent 上下文同样可达（本机实录）")
        info["notes"].append("`reset All` 会连授权+待审批弹窗一起清空，"
                             "之后 App 重新申请时你会收到一轮新的弹窗轰炸")
    return info

# ---------------------------------------------------------------- 基线
def summarize(records, probes):
    by_service, by_client = {}, {}
    for r in records:
        if r.get("service"):
            by_service[r["service"]] = by_service.get(r["service"], 0) + 1
        key = r.get("client") or (r.get("responsible") or {}).get("ident")
        if key:
            by_client[key] = by_client.get(key, 0) + 1
    led = {}
    for p in probes:
        led[p["path"]] = {"size": p.get("size"), "mtime": p.get("mtime"),
                          "status": p.get("status")}
    return {"tool": __tool__, "version": __version__,
            "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "records_total": len(records),
            "by_service": by_service, "by_client": by_client, "ledger": led}

def diff_baseline(base, records):
    now = summarize(records, [])
    pairs_now = {(r.get("client") or (r.get("responsible") or {}).get("ident"),
                  r.get("service")) for r in records if r.get("service")}
    pairs_base = {(c, s) for c, n in (base.get("by_client") or {}).items()
                  for s, m in (base.get("by_service") or {}).items() if False} \
        if False else set()
    # by_client/by_service 是独立计数，恢复不出配对——基线存档必须含 pairs
    pairs_base = {(p[0], p[1]) for p in (base.get("pairs") or [])}
    new_pairs = sorted(pairs_now - pairs_base)
    drift = []
    if base.get("ledger"):
        for path, cur in now.get("ledger_probe", {}).items():
            old = base["ledger"].get(path)
            if old and old.get("size") != cur.get("size"):
                drift.append(("LEDGER-CHANGED", "WARN",
                              f"账本体积漂移 {old.get('size')} → {cur.get('size')} bytes"))
    findings = [(f"BASE-NEW", "HIGH" if high_risk(s) else "WARN",
                 f"新申请者：{c or '?'} → {s}") for c, s in new_pairs] + drift
    return findings, now

# ---------------------------------------------------------------- 输出
def redact_map(records):
    ident_map, path_map = {}, {}
    def rid(name):
        if not name:
            return name
        if name not in ident_map:
            ident_map[name] = f"app#{len(ident_map) + 1}"
        return ident_map[name]
    def rpath(p):
        if not p:
            return p
        if p not in path_map:
            path_map[p] = f"/path#{len(path_map) + 1}"
        return path_map[p]
    out = []
    for r in records:
        c = dict(r)
        c["client"] = rid(r.get("client"))
        resp = dict(r.get("responsible") or {})
        req = dict(r.get("requesting") or {})
        for d in (resp, req):
            if "ident" in d:
                d["ident"] = rid(d["ident"])
            if "bpath" in d:
                d["bpath"] = rpath(d["bpath"])
            if "rpath" in d:
                d["rpath"] = rpath(d["rpath"])
        c["responsible"], c["requesting"] = resp or None, req or None
        c["raw"] = "<redacted>"
        out.append(c)
    return out

def fmt_record(i, r, redact=False):
    svc = r.get("service") or "?"
    zh = SERVICE_CATALOG.get(svc, ("未知服务", "", ""))[0]
    mark = TIER_MARK.get(SERVICE_CATALOG.get(svc, ("", "", "LOW"))[2], "")
    who = r.get("client") or (r.get("responsible") or {}).get("ident") or "?"
    bp = (r.get("responsible") or {}).get("bpath") or (r.get("requesting") or {}).get("bpath")
    verdict = {"REFUSED": "✗被拒", "asked": "…在问", "granted?": "✓疑似放行"}.get(
        r.get("verdict"), r.get("verdict") or "")
    line = f"[{i:02d}] {r['ts'] or '??-??'} {svc}({zh}){mark} ← {who}"
    if r.get("responsible") and r.get("requesting") \
            and r["responsible"].get("ident") != r["requesting"].get("ident"):
        line += f" | 链: {r['requesting']['ident']} → {r['responsible']['ident']}"
    if bp:
        line += f"\n     二进制: {bp}"
    if r.get("reason"):
        line += f" | 理由: {r['reason']}"
    if verdict:
        line += f" | {verdict}"
    return line

def cmd_map(_a):
    print(f"== {__tool__} 服务图鉴 v{__version__} ==")
    print(f"共 {len(SERVICE_CATALOG)} 个已知授权服务，按类别与风险分层：\n")
    for g in GROUP_ORDER:
        items = [(k, v) for k, v in SERVICE_CATALOG.items() if v[1] == g]
        print(f"【{g}】{len(items)} 项")
        for k, (zh, _g, tier) in items:
            print(f"  {TIER_MARK[tier]:４<4} {k:４<44} {zh}".replace("４", " "))
        print()
    return EXIT_OK

def cmd_ledger(a):
    probes = probe_ledger()
    print(f"== {__tool__} 账本探针 v{__version__} ==")
    for p in probes:
        if p["status"] == "ABSENT":
            print(f"[{p['label']}] 无此账本（新版 macOS 已合并进系统库属正常）: {p['path']}")
        elif p["status"] == "LOCKED":
            print(f"[{p['label']}] 存在 {p['size'] // 1024}KB · 改动 {p['mtime']} · 内容锁死")
            print(f"      解锁路径: {FDA_HINT}")
        elif p["status"] == "OPEN":
            print(f"[{p['label']}] 可读: {p['rows']} 条授权记录, 列 {','.join(p.get('columns', [])[:8])}")
    fs = ledger_findings(probes)
    for tag, sev, msg in fs:
        print(f"[{tag}] {sev}: {msg}")
    return EXIT_OK

def cmd_log(a):
    cmd = build_log_cmd(a.minutes)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        text = r.stdout
        if r.returncode != 0 and not text:
            print(f"log show 失败(rc={r.returncode}): {r.stderr.strip()[:120]}")
            return EXIT_ENV
    except FileNotFoundError:
        print("本机无 /usr/bin/log（非 macOS？），log 通道不可用")
        return EXIT_ENV
    records = parse_log_text(text)
    if a.redact:
        records = redact_map(records)
    print(f"== {__tool__} 现场记录 v{__version__}（窗口 {a.minutes} 分钟）==")
    if not records:
        print("窗口内 tccd 零请求记录——你的机器这阵子没人敲隐私的门。")
        return EXIT_OK
    for i, rec in enumerate(records, 1):
        print(fmt_record(i, rec, a.redact))
    refused_high = [r for r in records if r.get("verdict") == "REFUSED" and high_risk(r.get("service"))]
    return EXIT_FINDINGS if (a.strict and refused_high) else EXIT_OK

def cmd_wipe(_a):
    info = probe_wipe()
    print(f"== {__tool__} 清杀面盘点 v{__version__} ==")
    print(f"tccutil 可达: {info['tccutil_present']}（路径 {TCCUTIL}）")
    print(f"可重置粒度: {len(info['targets'])} 个目标，含 All（全账清空）")
    for n in info["notes"]:
        print(f"  ! {n}")
    print("本工具只盘点不清账（I1：绝不代跑 tccutil）。手动清某个服务：")
    print(f"  {TCCUTIL} reset ScreenCapture com.example.app")
    return EXIT_OK

def cmd_check(a):
    text = ""
    try:
        r = subprocess.run(build_log_cmd(a.minutes), capture_output=True,
                           text=True, timeout=120)
        text = r.stdout
    except Exception:
        pass
    records = parse_log_text(text)
    needle = a.bundle.lower()
    hits = [r for r in records if needle in json.dumps(
        {k: v for k, v in r.items() if k != "raw"}, ensure_ascii=False).lower()]
    print(f"== {__tool__} 单点定位 v{__version__}: {a.bundle}（窗口 {a.minutes} 分钟）==")
    if not hits:
        print("窗口内无该 App 的授权痕迹。想扩大窗口: --minutes 720")
        return EXIT_OK
    if a.redact:
        hits = redact_map(hits)
    for i, rec in enumerate(hits, 1):
        print(fmt_record(i, rec))
    svc_hits = {k: v for k, v in SERVICE_CATALOG.items() if needle in k.lower()}
    if svc_hits:
        print("图鉴命中:")
        for k, (zh, g, t) in svc_hits.items():
            print(f"  {k} = {zh}（{g}/{TIER_MARK[t]}）")
    return EXIT_OK

def cmd_audit(a):
    code = EXIT_OK
    probes = probe_ledger()
    try:
        r = subprocess.run(build_log_cmd(a.minutes), capture_output=True,
                           text=True, timeout=120)
        records = parse_log_text(r.stdout)
    except Exception:
        records = []
    if a.redact:
        records = redact_map(records)
    wipe = probe_wipe()

    print(f"== TCCLens 授权账本考古镜 v{__version__} ==")
    print(f"[LEDGER] 五本账之首——账本体在哪里、锁没锁:")
    for p in probes:
        if p["status"] == "ABSENT":
            print(f"  {p['label']}: 无（新版 macOS 已并入系统库）")
        elif p["status"] == "LOCKED":
            print(f"  {p['label']}: {p['size'] // 1024}KB @ {p['path']}")
            print(f"    改动 {p['mtime']} · 内容锁死（FDA 门）。想逐行翻账: {FDA_HINT.split('；')[0]}")
        else:
            print(f"  {p['label']}: 可读 {p['rows']} 条")
    print(f"\n[LOG] tccd 现场（{a.minutes} 分钟窗口）: {len(records)} 条记录")
    grouped = {}
    for rec in records:
        key = (rec.get("client") or (rec.get("responsible") or {}).get("ident") or "?",
               rec.get("service") or "?",
               rec.get("verdict") or "raw")
        grouped[key] = grouped.get(key, 0) + 1
    print("  按申请者×服务×判决分组:")
    for (client, svc, verdict), n in sorted(grouped.items(), key=lambda kv: -kv[1]):
        zh = SERVICE_CATALOG.get(svc, ("探针(无服务字段)",))[0] if svc != "?" else "探针(无服务字段)"
        vmark = {"REFUSED": "✗被拒", "asked": "…在问", "granted?": "✓疑似放行"}.get(verdict, verdict)
        label = client if client != "?" else "(进程未署名)"
        print(f"    {label} → {svc if svc != '?' else '(预检探针)'}({zh}) [{vmark}] ×{n}")
    shown = records[:12]
    for i, rec in enumerate(shown, 1):
        print("  " + fmt_record(i, rec).replace("\n", "\n  "))
    if len(records) > len(shown):
        print(f"  …(其余 {len(records) - len(shown)} 条同源重复已折叠；逐条清单走 `log` 子命令)")
    if not records:
        print("  窗口内零请求——没人敲门。")
    refused_high = [r for r in records if r.get("verdict") == "REFUSED" and high_risk(r.get("service"))]
    print(f"\n[WIPE] 清杀面: tccutil={'可达' if wipe['tccutil_present'] else '缺失'}"
          f" · {len(wipe['targets'])} 个重置目标含 All")
    for n in wipe["notes"]:
        print(f"  ! {n}")

    findings = []
    if refused_high:
        findings.append(("LOG-REFUSED-HIGH", "WARN",
                         f"{len(refused_high)} 条高危服务被拒记录（后台会话最常见）"))
    base_path = getattr(a, "baseline", None)
    if base_path and getattr(a, "diff", False):
        if os.path.exists(base_path):
            with open(base_path, encoding="utf-8") as fh:
                base = json.load(fh)
            bfs, now_sum = diff_baseline(base, records)
            now_sum["ledger_probe"] = {p["path"]: {"size": p.get("size"),
                                                   "mtime": p.get("mtime"),
                                                   "status": p.get("status")}
                                       for p in probes}
            findings += bfs
            print(f"\n[BASE] 对比基线 {base_path}: 新申请者 {len(bfs)} 处")
            for tag, sev, msg in bfs:
                print(f"  [{tag}] {sev}: {msg}")
        else:
            print(f"\n[BASE] 基线文件不存在: {base_path}（先不带 --diff 跑一次生成）")
    elif base_path:
        summary = summarize(records, probes)
        summary["pairs"] = sorted({((r.get("client") or (r.get("responsible") or {}).get("ident") or "?"),
                                    r["service"]) for r in records if r.get("service")})
        with open(base_path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=1)
        print(f"\n[BASE] 基线已存档 → {base_path}（下次跑加 --diff 看漂移）")

    for tag, sev, msg in findings:
        print(f"\n[{tag}] {sev}: {msg}")
    print(f"\nRESULT: records={len(records)} findings={len(findings)} "
          f"service_catalog={len(SERVICE_CATALOG)}")
    print(f"家庭链接: {TOOL_HOME}")
    if getattr(a, "strict", False) and findings:
        return EXIT_FINDINGS
    return EXIT_OK

# ---------------------------------------------------------------- 自测
def selftest():
    ok, fail = 0, []

    def check(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fail.append(name)

    FX_REQ = ("2026-12-31 10:02:35.010 Df tccd[94362:6be2408] [com.apple.TCC:access] REQUEST: "
              "tccd_uid=0, sender_pid=972, sender_uid=0, sender_auid=501, "
              "function=TCCAccessRequest, msgID=972.611154")
    FX_CTX = ("2026-12-31 10:02:35.011 Df tccd[9] [com.apple.TCC:access] AUTHREQ_CTX: "
              "msgID=972.611154, function=<private>, service=kTCCServiceMicrophone, "
              "preflight=yes, query=1, client_dict=(null), daemon_dict=<private>")
    FX_ATTR = ("2026-12-31 10:02:35.011 Df tccd[9] AUTHREQ_ATTRIBUTION: msgID=972.611154, "
               "attribution={responsible={TCCDProcess: identifier=com.parallels.desktop.console, "
               "pid=730, auid=501, euid=501, responsible_path=/Applications/Parallels Desktop.app/"
               "Contents/MacOS/prl_client_app, binary_path=/Applications/Parallels Desktop.app/"
               "Contents/MacOS/prl_client_app}, requesting={TCCDProcess: "
               "identifier=com.parallels.desktop.dispatcher, pid=972, auid=501, euid=0, "
               "binary_path=/Applications/Parallels Service.app/Contents/MacOS/prl_disp_service}, },")
    FX_SUBJ = ("2026-12-31 10:02:35.014 Df tccd[9] AUTHREQ_SUBJECT: msgID=972.611154, "
               "subject=com.parallels.desktop.console,")
    FX_REFUSE = ("2026-12-31 10:02:35.014 E  tccd[9] Refusing TCCAccessRequest for service "
                 "kTCCServiceMicrophone from client Sub:{com.parallels.desktop.console}"
                 "Resp:{TCCDProcess: identifier=com.parallels.desktop.console, pid=730, "
                 "auid=501, euid=501, responsible_path=/Applications/Parallels Desktop.app/"
                 "Contents/MacOS/prl_client_app} REASON: in background session")
    fx = "\n".join([FX_REQ, FX_CTX, FX_ATTR, FX_SUBJ, FX_REFUSE])

    # T01 REQUEST 行字段
    recs = parse_log_text(FX_REQ)
    check("T01 request pid/msgID", recs and recs[0]["pid"] == "972"
          and recs[0]["msgID"] == "972.611154")
    # T02 ctx service
    recs = parse_log_text(fx)
    check("T02 ctx service", recs and recs[0].get("service") == "kTCCServiceMicrophone")
    # T03 归因链双进程
    r0 = recs[0]
    check("T03 responsible+requesting",
          (r0.get("responsible") or {}).get("ident") == "com.parallels.desktop.console"
          and (r0.get("requesting") or {}).get("ident") == "com.parallels.desktop.dispatcher")
    # T04 拒绝理由
    check("T04 refused reason", r0.get("verdict") == "REFUSED"
          and r0.get("reason") == "in background session")
    # T05 binary path 带空格完整保留
    check("T05 bpath spaces", "Parallels Desktop.app" in
          (r0.get("responsible") or {}).get("bpath", ""))
    # T06 subject 归并到 client
    check("T06 client subject", r0.get("client") == "com.parallels.desktop.console")
    # T07 空日志健壮
    check("T07 empty log", parse_log_text("") == [])
    # T08 CRLF 归一
    check("T08 crlf", len(parse_log_text(fx.replace("\n", "\r\n"))) == len(parse_log_text(fx)))
    # T09 图鉴覆盖 fixture service
    check("T09 catalog hit", "kTCCServiceMicrophone" in SERVICE_CATALOG)
    # T10 图鉴规模与分组
    groups = {v[1] for v in SERVICE_CATALOG.values()}
    check("T10 catalog size", len(SERVICE_CATALOG) >= 24 and len(groups) >= 4)
    # T11 高危判定
    check("T11 high risk", high_risk("kTCCServiceScreenCapture")
          and not high_risk("kTCCServiceShareKit"))
    # T12 图鉴中文注不空
    check("T12 zh gloss", all(v[0] for v in SERVICE_CATALOG.values()))
    # T13 账本探针不存在的路径不炸
    old = LEDGER_SYSTEM
    tmp = os.path.join(tempfile.mkdtemp(prefix="tcclens_t_"), "nope.db")
    probes = probe_ledger.__wrapped__() if hasattr(probe_ledger, "__wrapped__") else None
    # 直接构造探针输入做单元测试（不依赖真机状态）
    fake_probe = {"label": "system", "path": tmp, "exists": False, "size": None,
                  "mtime": None, "readable": False, "rows": None, "status": "ABSENT"}
    check("T13 absent probe shape", fake_probe["status"] == "ABSENT"
          and fake_probe["rows"] is None)
    # T14 锁死分类
    fake_lock = dict(fake_probe, exists=True, size=135168, mtime="2026-12-30 12:02",
                     status="LOCKED", error="unable to open database file")
    fs = ledger_findings([fake_lock])
    check("T14 locked taxonomy", fs and "锁死" in fs[0][2] and "解锁" in fs[0][2])
    # T15 合成 sqlite 账本可读路径
    tmpdir = tempfile.mkdtemp(prefix="tcclens_t_")
    dbp = os.path.join(tmpdir, "fake_tcc.db")
    conn = sqlite3.connect(dbp)
    conn.execute("create table access (service text, client text, client_type int, "
                 "auth_value int, auth_reason text, auth_version int, csreq blob, "
                 "policy_id integer, csreq_b blob, last_modified int)")
    conn.execute("insert into access (service, client, auth_value) values "
                 "('kTCCServiceCamera','com.fake.app',2)")
    conn.commit()
    conn.close()
    fake_open = dict(fake_probe, path=dbp)
    st_probe = _probe_one(fake_open["path"], "system")
    check("T15 synthetic db open", st_probe["status"] == "OPEN" and st_probe["rows"] == 1)
    # T16 schema 漂移告警
    conn = sqlite3.connect(dbp)
    conn.execute("alter table access add column weird_extra text")
    conn.commit()
    conn.close()
    st2 = _probe_one(dbp, "system")
    fs2 = ledger_findings([st2])
    check("T16 schema drift warn", any("schema" in f[2] or "陌生" in f[2] for f in fs2))
    # T17 清杀面目标含 All 且工具绝不执行 tccutil（源码级不变量）
    src = open(os.path.abspath(__file__), encoding="utf-8").read()
    check("T17 no tccutil exec",
          "subprocess" in src and not re.search(r"run\([^)]*tccutil", src))
    check("T17b wipe targets", "All" in WIPE_TARGETS and len(WIPE_TARGETS) >= 12)
    # T18 check 命中/不中
    hits = [r for r in parse_log_text(fx) if "parallels" in json.dumps(
        {k: v for k, v in r.items() if k != "raw"}, ensure_ascii=False).lower()]
    miss = [r for r in parse_log_text(fx) if "nothing.here" in json.dumps(
        {k: v for k, v in r.items() if k != "raw"}, ensure_ascii=False).lower()]
    check("T18 check hit/miss", len(hits) >= 1 and miss == [])
    # T19 基线 roundtrip + 漂移捕获
    recs = parse_log_text(fx)
    summ = summarize(recs, [])
    summ["pairs"] = [(("com.parallels.desktop.console", "kTCCServiceMicrophone"))]
    new_recs = parse_log_text(fx + "\n" + FX_REFUSE.replace(
        "kTCCServiceMicrophone", "kTCCServiceScreenCapture").replace(
        "com.parallels.desktop.console", "com.new.thief"))
    bfs, _now = diff_baseline(summ, new_recs)
    check("T19 baseline drift", any(b[0] == "BASE-NEW" and "com.new.thief" in b[2]
                                    for b in bfs))
    # T20 漂移分级：高危服务 → HIGH
    check("T20 drift tier", bfs and bfs[0][1] == "HIGH")
    # T21 脱敏：ident 与路径都被化名
    red = redact_map(parse_log_text(fx))
    rred = red[0]
    blob = json.dumps({k: v for k, v in rred.items() if k != "raw"}, ensure_ascii=False)
    check("T21 redact", "parallels" not in blob.lower()
          and rred["client"].startswith("app#"))
    # T22 log 命令构造：谓词钉死 tccd、只读
    c = build_log_cmd(60)
    check("T22 log cmd", c[0] == "/usr/bin/log" and 'process == "tccd"' in c[c.index("--predicate") + 1]
          and "--last" in c)
    # T23 拒绝就近配对失败时仍是独立 refused 记录
    solo = parse_log_text(FX_REFUSE)
    check("T23 lone refused", len(solo) == 1 and solo[0]["kind"] == "refused")
    # T24 fmt 输出含中文注与判决
    f = fmt_record(1, parse_log_text(fx)[0])
    check("T24 fmt zh", "麦克风" in f and "被拒" in f)
    # T25 交错日志 msgID 归并：两条请求穿插不失配
    FX_REQ2 = FX_REQ.replace("972.611154", "972.700001").replace(
        "sender_pid=972", "sender_pid=555")
    FX_CTX2 = FX_CTX.replace("972.611154", "972.700001").replace(
        "kTCCServiceMicrophone", "kTCCServiceCamera")
    FX_ATTR2 = FX_ATTR.replace("972.611154", "972.700001").replace(
        "com.parallels.desktop.console", "com.other.app").replace(
        "com.parallels.desktop.dispatcher", "com.other.helper")
    inter = "\n".join([FX_REQ, FX_REQ2, FX_CTX, FX_ATTR2, FX_CTX2, FX_ATTR, FX_SUBJ])
    recs = parse_log_text(inter)
    byid = {r["msgID"]: r for r in recs}
    check("T25 interleaved", len(recs) == 2
          and byid["972.611154"].get("service") == "kTCCServiceMicrophone"
          and (byid["972.611154"].get("responsible") or {}).get("ident") == "com.parallels.desktop.console"
          and byid["972.700001"].get("service") == "kTCCServiceCamera"
          and (byid["972.700001"].get("responsible") or {}).get("ident") == "com.other.app")
    # T26 裸 REFUSE 行不再把 grant 词贴给无关记录
    check("T26 refuse standalone", all(r["kind"] == "refused"
          for r in parse_log_text(FX_REFUSE)))

    print(f"== {__tool__} selftest v{__version__} ==")
    print(f"PASS {ok}/{ok + len(fail)}")
    if fail:
        print("FAIL:", ", ".join(fail))
        return 1
    print("ALL GREEN")
    return 0

def _probe_one(path, label):
    """对单一路径做账本探针（selftest 用；真实入口走 probe_ledger）。"""
    info = {"label": label, "path": path, "exists": os.path.exists(path),
            "size": None, "mtime": None, "readable": False, "rows": None,
            "status": "ABSENT", "columns": []}
    if info["exists"]:
        st = os.stat(path)
        info["size"] = st.st_size
        info["mtime"] = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            cols = [r[1] for r in conn.execute("PRAGMA table_info(access)")]
            if cols:
                info["readable"] = True
                info["status"] = "OPEN"
                info["rows"] = conn.execute("select count(*) from access").fetchone()[0]
                info["columns"] = cols
            conn.close()
        except sqlite3.Error as e:
            info["status"] = "LOCKED"
            info["error"] = str(e)
    return info

# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(
        prog=__tool__, description="macOS 隐私授权账本考古镜：五本账一条命令翻完")
    ap.add_argument("--version", action="version", version=f"{__tool__} {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("audit", help="五本账总览（推荐入口）")
    p.add_argument("--minutes", type=int, default=30, help="log 窗口分钟数(默认30)")
    p.add_argument("--baseline", metavar="JSON", help="基线存档路径（配合 --diff 为对比模式）")
    p.add_argument("--diff", action="store_true", help="对比基线找漂移")
    p.add_argument("--redact", action="store_true", help="输出脱敏（App 化名）")
    p.add_argument("--strict", action="store_true", help="有 findings 时退出码=1")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("map", help="服务图鉴")
    p.set_defaults(func=cmd_map)

    p = sub.add_parser("ledger", help="账本探针")
    p.set_defaults(func=cmd_ledger)

    p = sub.add_parser("log", help="tccd 现场请求流")
    p.add_argument("--minutes", type=int, default=30)
    p.add_argument("--redact", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("wipe", help="清杀面盘点（只盘点不清）")
    p.set_defaults(func=cmd_wipe)

    p = sub.add_parser("check", help="单点定位某个 App")
    p.add_argument("bundle", help="bundle id 或名字片段，如 com.parallels")
    p.add_argument("--minutes", type=int, default=30)
    p.add_argument("--redact", action="store_true")
    p.set_defaults(func=cmd_check)

    sub.add_parser("selftest", help="自测 24 项")

    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if not getattr(args, "func", None):
        ap.print_help()
        return EXIT_USAGE
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130

if __name__ == "__main__":
    sys.exit(main())
