# CHANGELOG — tcclens

## 0.1.1 (2026-12-31)

**fixed**
- 日志交错失配：四类行（REQUEST/CTX/ATTRIBUTION/SUBJECT）原按「相邻归并」，
  真机日志高并发交错时 755/1309 条记录归属失败（分组桶显示 ?）。改为
  msgID 索引归并——同 msgID 的行精确合流，新增交错自测（T25）。
- 被拒记录双计数：请求记录标 REFUSED 后，独立 refused 行仍留在清单里，
  分组桶 ×84×84 重复。配对成功的 refused 行现在从清单剔除。
- audit 输出刷屏：2000+ 条逐行打印不可用。改为「分组汇总 ×N + 前 12 条样例」，
  逐条清单走 `log` 子命令。
- 图鉴缺 `kTCCServiceSystemPolicyAppBundles`（扫描已装App清单）条目，
  check 输出里显示「未知服务」。
- schema 漂移告警只查「缺列」不查「陌生列」——漂移检测两个方向都要管（T16 抓到）。

**verified**
- 本机 27 实测：6 分钟 564 次授权请求全捕获；Parallels 后台 56 次麦克风/摄像头
  被拒实录；Hermes/Codex/AdsPower/-Mail 等申请者逐一归因；selftest 27/27。

## 0.1.0 (2026-12-31)

- 首版：五本账（服务图鉴/账本探针/tccd 现场流/清杀面盘点/基线漂移）+
  `--redact` 脱敏 + selftest 24 项。
- 狗粮实录：首跑 audit 就抓到 Hermes Desktop 自己在申请完全磁盘访问——
  考古镜第一个考古对象是装它的人。
