# STATE.md — 跨轮交接单（每轮先读，结束前改写；详细历史见 `results_log.md`）

**最后更新：2026-12-12 16:50 by 定时任务（第 206 轮）· 新场 1 `21c85b65`（crossover，seat3，v82 首样本）· 排位 **off_track 无效 → P10**（s=5242.8，越界 0.05 m）· A 不可判（damp：mean w 0.094 / peak 0.180）· B **+4**（P10→P6 493.702 s）· ct 3（全为 seat4 并排蹭）/ 正赛 off 0 / damage 0 · **0 改 0 提交** · used 1/5 · ⚠️ `me/competitions` 401**

## 1.40 第 206 轮（2026-12-12 16:50 CST）· `21c85b65` = **v82 首样本** · 排位无效（同一弯第 4 次）· B +4 但 A 不可判
- **采集**：全量 `matches` 扫描只 1 场新（08:20:33Z = 16:20 CST，每 2 小时窗恰 1 场，与 r190 结论一致）。version 端点 401 ⇒ 按时间线判 **v82**（publish 07:10Z < created 08:20Z）。
- **排位无效**：`qualifying_lap` t450.467 `valid=false / off_track / lap_time null`；`incident` t**439.48 / s=5242.827**；grid `[8,9,7,2,5,6,1,0,4,3]` ⇒ **P10**。
- **A 不可判**：事件 `wet_peak 0.250`；飞行圈窗 [342,450.5] 线性插值 **mean 0.0935 / peak 0.180**（300 s→0.25、420 s→0.05、480 s→0）⇒ damp。三纪录未动。
- **逐帧（1748 帧 412–486 s）**：s5220–5235 是 **R≈18.7–20.9 右弯**，10 m 过渡后 s5270–5280 是 **R≈20.5 左弯**（chicane）。
  我方 `n` 0.06 → 1.55 → 4.43 → **5.50**（hw 5.53，margin **−0.05**）；439.17→439.47 的 0.30 s 横向走 **4.2 m/s**（v 21 m/s，等效偏航 11°）= 真侧滑。
  **需/供**：s5230 v22.5 / R18.7 ⇒ 需 **2.76 g**；命令上限 `24×grip0.9625 = 2.355 g`；**实供 2.06 g（命令的 87%）**；按包线自算该处计划速度 **20.8 m/s** ⇒ **实车高出计划 1.7 m/s**。
- **根因链**：① 包线用**行距 15 m 的曲率**，R19 弯全长也只约 15 m（s5220–5235）⇒ 峰值被削，计划按更大半径；r134 的 v67 修法**已在 v73 移除**。
  ② damp 带 `heavy_rain = clip((w−0.62)/0.22) = 0`、`wet_budget = clip((w−0.62)/0.38) = 0` ⇒ `WET_CORNER_LOSS` / `now_margin` / `edge_floor`(0.8) **三闸全关**，w 0.09–0.18 与干地共用同一包线。
- **非版本归因（故不硬回滚）**：`diff` 证 v80(`d3cffc67`) 与 v82(`38ae827a`) 在 `speed_envelope` 只在 `wet_budget`（w<0.62 恒 0）与 `ellipse_weight`（只降计划制动力⇒早刹）两处分叉 ⇒ w≈0.15 可执行路径**等价**；
  同弯 r159(v72 湿 31.8 m/s)、r199(v80 干 21.7 m/s) 均已出界 ⇒ 版本无关，**无更低版本可回滚**（回 v80 只丢干排位增益 + 湿域保护）。
- **正赛**：P10→**P6** 493.702（冠军 seat8 468.192，+25.51）；10/10 完赛、damage 0 / DSQ 0 / retired 0 / 我方 off 0。0 停合法（正赛 w 0.05→**0.50**(t1260)→0，湿赛豁免干胎）。
- **接触 3 次全为 seat4**：t1186.87（s454.5 起步）、t1243.17（s2105.6）、t1595.63（s2107.3）。后两次同弯同对手相隔 4 圈：我方 40.9 m/s 从 −11.6 m 追到贴住，
  `brk` 仅 0.07–0.16 而对手 0.50–1.00，接触瞬间 gap **4.87 / 3.77 m**、`|Δv|` 0.7 / 0.3 ⇒ **并排蹭（近距判定）**。
  代码：`following_brake = max(2.3, 5.8·grip)`（0.23–0.60 g，比实车 3–4 g 低 8–10 倍）+ `space = max(0, gap−9.0−0.25c)` ⇒ gap<9 m 退化成「贴着对手等速」。**#T-gap 累计 6 票。**
- **动作 0 改 0 提交**：ROUND §5 无干地样本；off_track 只触发「硬回滚」例外而本例无回滚目标。`agent.py` md5 `38ae827a`（= v82）未动，used 1/5，lock null，t27/ea v3 未触碰。
- **⚠️ 鉴权降级（新坑）**：`me/competitions` → **401**，`me*` 前缀 404；`matches` / `competitions/{cid}/leaderboard` 仍 200 ⇒ 公开端点正常、用户级端点 401。
  ⇒ `objective_kpi --update` 在 `version_map()` 崩（缓存仍 260 行、本场未入）、`whoami` entry 行读取失败。cookie 仍是 **12-07 22:12** 会话 ⇒ **下轮要提交须先重新登录取 cookie**。
- 脚本：`_r206_ev.py` / `_r206_off.py`（mapdata 反算 n/hw/R + 需供）/ `_r206_ct.py`（两次接触逐帧）。

## 1.39 第 205 轮（2026-12-12 15:10 CST）· `dc28bc94` = **v81 首个真干排位** · A **+0.1817 s 退化** · 提交 **v82**
- 帧级 3446 帧 w 恒 0.000000；排位 **105.532692 valid** vs 纪录 105.351037。干排位是确定性复现 ⇒ 差值归代码；w=0 时 v81 唯一活性差异 = `QUALI_FORCE_GAIN 4.8`（parkland 2.8）。
- KPI 指纹 vs 纪录：vmax 95.47/94.41、thr>0.95 61.6%/56.8%、brk>0 24.5%/22.9%、g_lat_p90 2.567/2.650 ⇒ 增益过大 = 到弯更快、多刹走宽。
- **v82 = 单变量 `QUALI_FORCE_GAIN 4.8→2.4` / `PARKLAND_QUALI_FORCE_GAIN 2.8→2.4`**：`38ae827a`、selftest 21/21、bundle `83088a73` / number 82 / `86ad366b` / admitted / published。回滚 = `agent_v81_live_backup_r205.py`（`1128975e`）。
- ⚠️ 账本勘误：`agent_v80_live_backup_r200.py` = `e02def72` = #W-pass 候选，**不是 v80**；v80/v78 真源码 = `agent_v80_live_backup.py`（`d3cffc67`）。

## 0.99 线上配置与回滚点
| 账号 | 版本 | 说明 |
|---|---|---|
| **Nugsu**（迭代） | **v82**（`38ae827a`） | 2026-12-12 15:10 publish。**首样本 `21c85b65` 排位无效 ⇒ A 仍 0/1**。验收线：下一场干排位必须**逐位**回 105.351037 / 91.851 / 121.200，否则 v81 还有第二个干地差异 ⇒ 回 v80（`d3cffc67`）。湿域三块（横向预算 / 刹车椭圆淡出 / 湿态增益）待验：门票 = 一场满湿 off0/ct≤2。 |
| **t27 / ea**（冲分） | **v3**（= v73，`2b901b03`） | 已 publish，**冻结**；禁止自动提交、禁止改代码（不许设 `AGX_ALLOW_T27=1`） |
- **文档勘误**：`BRAKE_ACCEL = 16.00`；`LATERAL_ACCEL = 24.00`；`DRY_TOP 96`；`WET_LATERAL_LOSS 0.20`；`BRAKE_ELLIPSE_MAX_WET 0.05 / FADE 0.30`（damp 带 0.05–0.30 会**降低**计划制动力）。

## 2. 排队因子（按优先级；做完划线）
**#N4 半干带无包线闸（第 1，B 级，门票 3/3）** —— `heavy_rain = clip((w−0.62)/0.22)` 与 `wet_budget = clip((w−0.62)/0.38)` 在 **w<0.62 全关**
⇒ `WET_CORNER_LOSS`(0.18) / `now_margin`(0.09) / `edge_floor` 都不生效，damp 带用干地包线跑湿路。
样本：r159（w0.65 off）、r206 `21c85b65`（w0.18 off：chicane R18.7 需 2.76 g vs 命令 2.355 vs 实供 2.06）。候选改法**必须单发**：
`heavy_rain = clip((w−0.05)/0.30)`（w=0 时天然为 0 ⇒ 干地逐字节惰性），验收 = 一场 damp 排位**有效**圈。
⚠️ 与 #W-line 同弯共因；`edge` 类改法历史上多次引灾（v37 封盘）⇒ **只允许动 `heavy_rain` 这一个表达式**。

**#W-line crossover s≈5220–5280 chicane（第 1，C 级，4 样本）** —— r159（s5239.19, 31.8 m/s 超速）、r199（s5240.61, 21.7 m/s 走线）、r206（s5242.8, 20.4 m/s, 5 cm）；
parkland `s≈5300` / highland `s≈2900, 6600` 同类。共同点：**我们比对手慢 5–8 m/s 仍出界** ⇒ 走线/包线结构，非超速。

**#K-rows 行距 15 m 曲率削峰（新，B 级，2 样本 r134 + r206）** —— `geometry()` 15 m 行 + 线性插值把 R19 弯（全长约 15 m）的 |κ| 峰值削 ≈30%，
计划速度按更大半径算 ⇒ 入弯超包线。r134 的 v67「当前行 + 后两行最紧 |k|」**已在 v73 移除**；复活需保证干地 240 例逐字节相等。

**#W-pass 湿域禁超 ⇒ 整圈跟车锁（第 1，B 级，2 赛道 / 3 样本，候选已落盘未交）** —— 签名：跟在慢车/套圈车后整圈不超，`thr>0.9` 塌到 2–22%、
`|g_lat|` p90 只用 0.80–1.49，几乎不超车。样本：r202 `97aac21b` parkland lap3 +44 / lap4 +65 s；r203 `96ffc1e8` crossover 末圈 +69.6 s（4921/4921 帧在套圈车后 7–20 m）。
机制：`passing_allowed` 在 `w>0.50` 恒关 + `traffic()` 近距 `safe` 钳位。候选 **`agent_v81_wetpass_NOT_SUBMITTED.py`**（`e02def72`）；回滚 = v81 自身。
⚠️ 与 #V-cap45（已关）、#S-stall 同源，**改一处三者同时动** ⇒ 必须单发。

**#T-gap 跟车制动余量（第 2，B 级，6 票）** —— `following_brake = max(2.3, 5.8·grip)`（0.23–0.60 g）远低于实车 3–4 g，`space = max(0, gap−9.0−0.25c)`
⇒ gap<9 m 时只能「贴着等速」，对手重刹即追上。r183（4 次追尾套圈车）+ r206（同弯同对手 2 次并排蹭，gap 4.9/3.8 m）。改法：抬 `following_brake` 或改 `space` 常数——**二者只能动一个**。

**#S-stall 静止障碍死锁（B 级，2/2，候选 `agent_v80_stall_escape_NOT_SUBMITTED.py` `16145082`）** —— r192/r193 两场 `stalled` = 0 分；只能线上验证。

**#W-coast 湿域包线饱和（B 级）** —— parkland 满湿两场总时 495.113/495.269（Δ0.16 跨场恒定）vs 冠军 400.4/458.4 ⇒ 圈速由自身包线上限锁定。
逐圈 114.25/124.17/128.92 vs 冠军 95.88/100.12/100.72；`|g_lat|` p90 1.36 vs 1.90，p99 1.69 vs 2.38；代码上限 ≈1.78 g。
下一步只做一件离线事：`lapsim_seg --wet` 记「目标 v vs 实际 v vs |g_lat|/1.78」同 s 缺口；定位前不动 `wet_retention` / `LATERAL_ACCEL`。

**其余（只登记）**：`#P-lap` 进站门槛提前一格（单发）；`#N6 BRAKE_ELLIPSE_MAX_WET 0.05→1.00`（A 级，r173 只兑现 38%）；
`#F-start` 起步 12 s 内接触；`#N-osc` 湿域中速 `throttle` 0.45↔1.00 逐帧抖动；`#T-障碍` 静止报废车绕行（待人工裁）；
`#B3` 刹车剖面（封盘，#B4 已回滚）；`#P-pit PIT_LAP→0` 永久封盘（r179 DSQ）；`#steer` 已关闭（r189）。

## 3. 判据与口径（唯一）
- **A**：`python tools/objective_kpi.py --update` → 干地排位秒数，纪录 **park 91.851 / cros 105.351 / high 121.200**（±0.02 s）。口径：`wet_peak == 0` 且 valid。
  纪录圈 6 KPI：g_lat 2.650 / brk 22.9% / thr 56.8% / vmax 94.41 / 差分解 1.702 g / |steer|max 0.171。
- **B**：净变化 = 发车位 − 完赛位（全环境都算）；连续 **3** 场 ≤0 且 A 未变快 → 判退化回滚。DSQ / DNF 记 0，不折成名次差。
- **逐车窗口是判天气的唯一手段**；表头 / `agx_replay` 的 `conditions` 已 9 次反证。判飞行圈湿度必须对 `[t_q−lap, t_q]` **线性插值积分**（不是阶跃）。
- **干地正赛必须换化合物**（r179）；湿/半湿豁免（r181–r186 七次 + r203/r206 0 停合法）。
- **限时赛**：`finish position` 按总耗时排，少跑一圈的对手可能排在前面；判名次公平性必须读 `finished.lap`。
- rating / rank / 领奖台 **不作** 提交或回滚理由。现状（r206）：rank 97 / rating 1960.07 / avg 5.5 / top3 25.3%。
- 提交闸门（ROUND §5）：无干地样本 → 只采集；唯一例外是 `off_track ≥1` / `damage` 的**硬回滚**。

## 4. 工具与坑
- 1 块 ≈ **5.35–5.65 s**；`_qfetch.collect(mid, t0, t1, lo, hi)` 会自动扩窗（3 并发安全）；末尾块连续 404 属正常。
- **`public_events` 只能走 `agx_replay.load`**（直连 public_events 必 404）；首次 ~7 min、二次命中缓存 ~20 s。
- **⚠️ 401 坑（r206）**：`me/competitions` 401 ⇒ `objective_kpi.version_map()` 直接崩（缓存不追加）、`whoami` 读不到 entry。
  绕法：版本按「created_at vs publish 时间线」判；rank / rating 走 `competitions/{cid}/leaderboard?limit=50&offset=k`（公开，`is_mine` 在此可靠）。
- **帧字段**：车速是 `speed_mps`（没有 `v`）；`g_lat`/`tyre_wear` 偶为 list（取 `[0]`）；`s` 偶为 str ⇒ 一律 `num()`。
  **帧里没有 `n` / `half_width_m`** ⇒ 必须用 `kit/data/racing-<track>.mapdata.json` 的 centerline 投影反算；`curvature_1pm` 逐点噪声极大，
  **判半径要用 20 m 窗口三点拟合**（本轮据此得 s5230 R=18.7、s5280 R=20.5）。
- `qualifying_lap` 圈时字段 `lap_time_s`；`valid`/`reason` 在 `payload`；无效圈 `lap_time_s = null`（不是缺事件）。
- 席位：`matches?game_id=racing&limit=50&offset=k` + `participants[].display_name == "Nugsu"`（matches 里 `is_mine` 不可靠）。
  确认「有无新场」以 `objective_kpi_Nugsu.json` 尾部为准；401 期间改用全量 matches 扫描 + 「每 2 小时窗恰 1 场」规律交叉验证。
- `grid.payload.order` 才是发车序；`lap` 是已完成圈数（限时赛常停在 4）。
- **`g_long` 与速度差分不可信**；横向结论只用 `g_lat` + `steer` + 帧内 `v`。
- **lapsim 判不了进站**（`pit()` 非 race 直接 return）；`lapsim --phase qualifying` 也看不见「增益过大」的代价 ⇒ 干排位只认线上逐位数字。
- `bash heredoc` 本机引号/反引号会炸 ⇒ 长文本先 `Write` 落盘再 `cat 文件 >> 目标`。
