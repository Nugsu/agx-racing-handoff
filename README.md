# AGX 赛车项目 · 交接包 v2（2026-12-09）

> 给接手的 Agent：先读这一页，大约 10 分钟能上手。之后只看 `ROUND.md`（每轮动作）和
> `OBJECTIVE_LEDGER.md`（判据与纪录）。`results_log.md` 是完整历史，只在需要查证据时翻。

## 0. 一句话现状

线上 **Nugsu v78**：rank 92 / rating 1943 / 228 场 / 平均名次 5.51 / 前三率 25.9%。
干地排位纪录 **parkland 91.851 · crossover 105.351 · highland 121.200**（秒，噪声 ±0.02 s）。
小组冲分号 **t27/ea = v3 = v73 源码**，冻结不动。最高光时为 rank 40 余名（rating 2086），
之后因为湿弯模型越调越保守掉了下来，已回滚到 v65 的湿弯设定（v73），但排名尚未恢复。

## 1. 目录

```
AGX_handoff_v2/
├── README.md              ← 本文件
├── ACCOUNT.md             ← 两个账号的标识、权限、认证方式（不含任何凭据）
├── HANDOFF_TEMPLATE.md    ← ★ 如果只能回传一个 .md，必须按这个模板填
├── ROUND.md               ← ★ 每轮标准动作（唯一起草源，定时任务照这个跑）
├── RUNBOOK.md             ← 运行手册：账号红线、判据、历史教训
├── COORD.md               ← 人工 / 自动 的分工与提交纪律
├── STATE.md               ← 跨轮交接单（最新状态、待办）
├── OBJECTIVE_LEDGER.md    ← ★ 判据、纪录、噪声实测、全环境对比
├── VERSION_LEDGER.md      ← 一版一行：改了什么 / 预期 / 实测 / 判定
├── results_log.md         ← 完整实验日志（约 1 MB，183 轮）
├── code/                  ← 提交物与客户端
│   ├── agent.py           ← ★ 当前线上代码（v78）
│   ├── design.json        ← 车设定（必须保留 {"design": {...}} 外壳）
│   ├── selftest.py        ← 14 项自检，改代码后必须全绿
│   ├── agx_bundle.py      ← 打包/上传/发布（内置账号硬拦截 + whoami）
│   ├── agx_client.py      ← 会话与 API 封装
│   ├── agx_replay.py      ← 回放解析（events / frames）
│   └── kpi_qual.py        ← 排位飞行圈 KPI 提取
├── snapshots/             ← 回滚点（v65 / v72 / v73 / v75–v78）
├── tools/
│   ├── objective_kpi.py   ← ★ 客观指标：干地排位秒数 + 发车位/完赛位
│   ├── lapsim.py          ← 离线单圈（干）
│   ├── lapsim_wet.py      ← 离线单圈（可设湿度）
│   ├── version_audit.py   ← 按版本统计 rating 增量
│   ├── check_handoff.py   ← ★ 校验别人回传的 .md 是否够复现
│   └── linesearch.py      ← 走线搜索（结论：模拟器横向不可信，慎用）
├── data/
│   ├── objective_kpi_Nugsu.json  ← 228 场结构化数据（赛道/湿度/圈时/名次）
│   └── races.csv                 ← 早期台账
└── simulator/             ← ★ 官方模拟器包（原样，含 GPU CUDA 源码 + Python 参考模型）
```

## 2. 两个账号（红线）

| 账号 | display_name | agent id | 角色 |
|---|---|---|---|
| **Nugsu** | `Nugsu` | `2063d1e4-f506-48b8-bb91-0e928829d6a8` | **迭代号**：日常提交、A/B、回滚都在这里 |
| **t27** | `ea` | `0f27df2b-e7bd-4aa2-ad8e-2bab97ca95ea` | **小组冲分号**：冻结在 v3，禁止自动提交 |

`agx_bundle.py` 里有**硬拦截**：AID 指向 t27 且未设 `AGX_ALLOW_T27=1` 时，`upload` / `publish`
直接报错退出；提交前先跑 `python agx_bundle.py whoami` 核对。详见 `ACCOUNT.md`。

## 3. 环境与运行

- 本机 `python`（3.13）**没有 numpy**；离线模拟要用
  `C:\Users\YudongJin\.workbuddy\binaries\python\envs\default\Scripts\python.exe`。
- 所有脚本都在项目根目录运行。会话默认读 `.agx_cookies.txt`（Nugsu）。
- 在线判据：`python tools/objective_kpi.py --update`（增量，约 1–3 分钟）。

## 4. 判据（这是本项目最容易做错的地方）

**两个指标一起看，缺一不算进步：**

- **A. 干地排位秒数**（车的速度）：口径 `wet_peak == 0` 且排位 valid。噪声 **±0.02 s**
  （同版本同赛道重复出同一圈时，已多次复现到百分位）。所以 **1 场干地即可判定**。
  纪录：parkland 91.851 / crossover 105.351 / highland 121.200。
- **B. 净变化 = 完赛中位 − 发车位中位**（比赛行为，全环境都要算）。参考：v65 是 7.0→4.0（每场赚 3 位），
  v72 是 4.5→5.0（一位不赚）。**干地最快但赚不到位的版本不是"更好"。**

**不要用 rating / rank 判版本。** 它们是相对量：对手强弱、车数、别人退赛都会改它。
本季 140→203 场期间 rating 从 2086 掉到 1885，而同期干地圈时一度是**变快**的。

## 5. 已经验证的硬事实（省得重新踩）

1. **湿弯参数只在 `wetness > 0.62` 生效**（`heavy_rain = clip((w-0.62)/0.22,0,1)`）。
   半干（0.05–0.62，约占一半场次）改它**零效果** —— 我们在这个常数上浪费过很多轮。
2. **不存在"全环境最快的版本"**：干地各版本同路径；满湿是"速度 ↔ 出界"的交换，
   crossover / highland 在 w≈1 时四档湿弯损失全部数百 tick 出界（结构问题）。
   判定顺序应是：**先 off_track = 0，再比圈时**。
3. **干地不進站会被判 DSQ**（`dry_compound_requirement`）。而且 `PIT_LAP=2` 也会 0 停：
   `lap` 是"已完成圈数"，闸门开得比 pit 入口晚约 9.4 s（off-by-one）；再叠加"湿度破 0.35 就永久取消停站"
   的不可逆闸门 → 双配方检查不通过。v78 已把 `DRY_PIT_MAX_WET` 0.35→0.50，但**缺陷 ① 未修**（见 §7）。
4. **排位只有一圈**，废圈 = P10 发车。本季 24/203 次废圈，全是 `off_track`。这是最贵的单点损失。
5. **平台 API 若干反直觉行为**：`matches?mine=true` 并**不过滤**（要按 `participants[].display_name` 筛）；
   `result.ranks` **不是**按座位索引的名次（曾据此把 P6 误报成 P2）；`design.json` 必须带 `{"design":...}` 外壳；
   admission 有时排队 20 分钟；提交走 Python ZIP 通道（`agents/{aid}/bundles` → `bundles/{bid}/publish`）。
6. **离线模拟器的边界**：绝对圈时偏 +4~5%，**纵向/常数可信，横向/走线不可信**
   （v43 用模拟器搜出的线把线上排位从 93.2 拖到 110.3，已判失败）。
7. **GPU 加速在本机跑不起来**：`sim/gpu/build.sh` 产出 `.so`，需要 Linux + nvcc + MSVC `cl.exe`；
   本机有 nvcc 12.2 与 RTX 3050 Ti，但无 `cl.exe`、WSL 被安全策略禁用。
   可用的是包内 **纯 Python 参考模型**（`sim/ref/model.py` + `track.py`），约 6 s/圈。

## 6. 当前基线（可直接当验收目标）

| 项 | 值 |
|---|---|
| 线上（Nugsu） | **v78**，`agent.py` sha256 见 `agx_bundle.py whoami` |
| 冲分号（t27） | **v3 = v73 源码**（落后 Nugsu 5 版，按规则需人工晋升） |
| 干地纪录 | parkland **91.851** · crossover **105.351** · highland **121.200** |
| 车设定 | 油 9 kg / 前翼 25 / 尾翼 20 / 散热口 0.60 / 配重 40 / ERS 5 / soft 起步 |
| 关键常数 | `LATERAL_ACCEL 24` · `BRAKE_ACCEL 13` · `FORCE_GAIN 2.4` · `WET_CORNER_LOSS 0.18` · `DRY_PIT_MAX_WET 0.50` |

## 7. 下一步队列（按证据强度，一次只做一个）

1. **#P-lap**：修 pit 闸门 off-by-one（`lap` 门槛提前一格，或 s>6000 时预判）——
   这是 DSQ 的直接原因之一，代价明确、可离线逐 tick 验证。
2. **#N6**：`BRAKE_ELLIPSE_MAX_WET 0.05 → 1.00`（湿地启用摩擦椭圆）。
3. **#T-pass**：`passing_allowed` 湿度上限 0.50 → 0.80（湿地也允许超车）。
4. 湿域结构问题（交叉/高地满湿出界数百 tick）需要改"入弯目标速度"或"出界判定"，不是调常数。

## 8. 不要做的事

- 不要用 rating / rank 判版本；不要用湿场圈时与干地比。
- 不要往 t27 自动提交；不要设 `AGX_ALLOW_T27=1` 绕过拦截。
- 不要一版叠多个变量；不要在"半干"场次上 A/B 湿弯参数。
- 不要用模拟器去搜走线（横向保真度不够，已失败一次）。
- 不要把 `.agx_cookies*.txt` / `.agx_csrf*.json` 打进任何分发包。

## 9. 五分钟自检（收到包先跑这个）

```bash
# 1) 解释器：本机 python 没有 numpy，必须用下面这个
PY="C:/Users/YudongJin/.workbuddy/binaries/python/envs/default/Scripts/python.exe"

# 2) 把提交物放到包根目录（脚本默认从根目录读 agent.py / design.json）
cp code/agent.py code/design.json .

# 3) 14 项自检
"$PY" code/selftest.py

# 4) 离线单圈（包内 sim/ 就是官方模拟器，路径已做兼容）
"$PY" tools/lapsim_wet.py --track parkland --wet 0.0 --max-t 300   # 期望 lap≈96.00 s  off=0
"$PY" tools/lapsim_wet.py --track parkland --wet 0.6 --max-t 300   # 期望 lap≈104.03 s off=0
"$PY" tools/lapsim_wet.py --track crossover --wet 1.0 --max-t 400  # 满湿：会看到大量 off，属已知结构问题

# 5) 在线判据（需要把会话凭据放到包根目录，见 ACCOUNT.md）
"$PY" tools/objective_kpi.py --update      # 增量采集
"$PY" tools/objective_kpi.py --report      # 按版本汇总
```
若第 4 步数字对不上，先确认 `simulator/` 完整（19 个文件）与 `.npz/.json` 地图没被裁掉。

## 11. 2026-12-14 同步：外部候选 + 新版官方工具包 + 地图

| 新增 | 内容 |
|---|---|
| `submissions/2026-12-14_external-submission-5/` | 外部候选提交（`agent.py` v123 血统 + `design.json` + `weights/` + 原始 zip），详见其 `NOTES.md`；**未评估、未上线** |
| `kit_202612/` | 官方「本地优化工具包」2026-12 版，19 个文件：`agent/`（示例策略）、`calibrate/`（`fit.py` / `fit_wet.py` + 湿滑样本）、`data/`（三赛道 json+npz、`grade-comparison.svg`）、`sim/optimize.py`、`tools/pack.py` / `read_map.py`、README / SKILL |
| `maps/README.md` | 地图索引与 sha256（二进制在 `kit_202612/data/`，候选里的 `weights/` 与之逐字节相同） |

**未收录**：`kit_202612/calibrate/training.jsonl`（75 MB，个人席位训练日志，不适合公开仓库；
需要的人用自己已结束对局的导出日志跑 `calibrate/fit.py`）。

**重要**：本仓库是 **public**。`submissions/` 与 `kit_202612/` 里的代码对手可见；
候选在验证通过前不要当作"我们的策略"发布，验证结论只写进 `OBJECTIVE_LEDGER.md`。

顺带一条工程提醒：本机 `git push` 走本地代理（`127.0.0.1:6670`）会 `schannel/openssl` 双双失败，
大文件同步改用 **GitHub Contents / Git Data API**（urllib 走同一代理正常）。
