# tcclens — macOS 隐私授权账本考古镜

> **你的 Mac 上有一本谁也看不见的账**：哪个 App 拿过麦克风、摄像头、屏幕录制、
> 完全磁盘访问……全部记在 `/Library/Application Support/com.apple.TCC/TCC.db` 里。
> 新版 macOS 把账本锁死（看得见文件、读不了内容），但门没关严——
> **tccd 的实时日志、tccutil 的清杀面，都是可以光明正大翻的旁路。**
> tcclens 五本账一条命令翻完，零依赖单文件，绝对只读。

零依赖单文件 CLI，Python 3.8+ 标准库，拷走就能跑。

与 [xprotectlens](https://github.com/tomlen045/xprotectlens) 咬合：
xprotectlens 管苹果防恶意软件的那本账（签名/YARA/清杀引擎），
tcclens 管你自己隐私的那本账（谁在申请什么、被放行还是被拒）。

## 五本账

| 账 | 命令 | 翻到什么 |
|---|---|---|
| MAP 服务图鉴 | `map` | 31 个 kTCCService 逐个点名（中文注+高危/中危分层）|
| LEDGER 账本探针 | `ledger` | TCC.db 在哪/多大/何时被改/锁没锁，锁死给 FDA 解锁路径 |
| LOG 现场记录 | `log` | tccd 调试日志实时授权流：谁在敲哪扇门、被放行还是被拒、归因链 |
| WIPE 清杀面 | `wipe` | tccutil 一键清账的爆炸半径盘点（只盘点，绝不清）|
| BASE 基线漂移 | `audit --baseline` | 存档快照，下次 diff 出「新出现的申请者」|

```bash
python3 tcclens.py audit                     # 五本账总览（推荐入口）
python3 tcclens.py audit --baseline base.json       # 存档基线
python3 tcclens.py audit --baseline base.json --diff  # 对比找漂移
python3 tcclens.py log --minutes 60          # 最近 1 小时的敲门现场
python3 tcclens.py check com.openai.codex    # 单点定位某个 App
python3 tcclens.py selftest                  # 自测 27 项
```

## 本机实录（macOS 27.0.1，2026-12-31）

* **6 分钟窗口 564 次授权请求**——你一次弹窗都没看到
* Parallels Desktop 后台会话 6 分钟敲麦克风/摄像头 56 次，**全部被拒**
  （后台会话没有授权资格，tccd 直接拒——但它在坚持敲）
* 归因链完整可见：`requesting(dispatcher) → responsible(console)`，敲门的替身一目了然
* 账本本体 108KB，**文件 644 全员可读、内容 SIP+FDA 双锁**——看得见摸不着
* `tccutil reset All` 不需要管理员密码、没有确认弹窗、没有审计日志——
  cron/agent 上下文同样能一键清空整本账（这也是 tcclens 只盘点不代跑的原因）

## 退出码即结论

| 码 | 含义 |
|---|---|
| 0 | 无 findings |
| 1 | 有 findings（`--strict` 时新漂移/高危被拒）|
| 2 | 用法错误 |
| 3 | 环境受限（非 macOS / log 通道不可用）|

## 不变量

* **I1 绝对只读**：永不写 TCC.db，永不调用 `tccutil reset`——盘点工具不能自己动账本
* **I2 证据不猜**：判决只来自真的读到的行；账本锁死就出 LOCKED+解锁路径，绝不编数据
* **I3 归因链完整**：responsible（负责进程）与 requesting（请求进程）成对呈现
* **I4 自测只在临时目录**：selftest 沙箱走 tempfile，绝不碰真实账本与真实授权

## 已知边界

* 判决词三档：`✗被拒`（日志实证）/ `…在问`（请求在途或结果未留痕）/ `✓疑似放行`
  （日志命中 grant 词但无终局行）——macOS 不在日志里给完整终局，工具不越界猜
* 预检探针（无服务字段的请求）归入「预检探针」桶，不硬安归属
* 读账本本体内容需要 FDA（完全磁盘访问），tcclens 默认走 tccd 日志旁路，不需要任何授权
* `--redact` 输出脱敏（App 化名 app#1/#2、路径化名），分享截图前建议先跑一遍

## 自测覆盖：27 项

夹具五行日志构造 / REQUEST 字段抽取 / msgID 交错归并（两条请求穿插不失配）/
拒绝理由提取 / 归因链双进程 / 二进制路径带空格 / CRLF 归一 / 空日志健壮 /
图鉴覆盖与分层 / 合成 sqlite 账本 OPEN 路径 / schema 漂移双向告警（缺列+陌生列）/
基线 roundtrip 与漂移捕获 / 漂移高危分级 / 脱敏字段覆盖 / tccutil 零调用不变量（源码级）/ 裸 REFUSE 独立性。

```bash
python3 tcclens.py selftest
# == tcclens selftest v0.1.1 ==
# PASS 27/27
# ALL GREEN
```

## License

MIT
