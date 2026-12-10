# STATE.md — 跨轮交接单（每轮先读，结束前改写；详细历史见 `results_log.md`）
**最后更新：2026-12-09 22:50 by 定时任务（第 186 轮）· `bc528a2b` parkland 全湿 · A 不可判 · B −5 · 机制=湿域 `passing_allowed` 全场关闭 · 0 改 0 提交 · used 4/5**

## 1.20 第 186 轮（2026-12-09 22:50）· `bc528a2b` parkland · **A 不可判（全湿）** · **B = −5** · **0 改 0 提交**
- **席位**：`participants` 确认 seat 6 = Nugsu，40 kg；v78 第 1 样本。表头写 `dry 0.0`（再次反证）；帧级正赛 **w 0.80–1.00（14033/14033 帧 ≥0.80）**。
- **A 不可判**：排位窗 t≈[852.8, 956.4]、w≈0.50→0.75（`wet_peak 0.999972`），`103.669156 valid`、全场第 3（杆位 seat4 100.959）。
  三纪录 **91.851 / 105.351 / 121.200 未动**；**干地断档 r181–r186 共 6 场**，最后干样本仍是 r180 `25e570e6` 105.351。
- **B = −5**：`grid [4,7,6,3,9,1,5,2,8,0]` ⇒ **P3** → `finished 8`（574.871 s，限时赛 576.2 s）；off 0 / damage 0 / **0 停合法（湿赛豁免双配方）** / ct 10（含 3 次撞静止报废车 seat5）。
  序列 `…/+2/−2/DSQ/−5` ⇒ **连续 3 场 ≤0**。
- **本轮唯一产出（代码已核对）**：`agent.py:469` `passing_allowed = PASS_ENABLED and rows and wetness < 0.50 and |curv|<0.003 …`
  ⇒ 本场 w 恒 ≥0.80，**576 s 内一次未开**。逐帧：L2 净空（gap_p50 99 m）111 s/圈、thr>0.9 **48%**、vmax 92.4；
  L3/L4 跟车（gap 11–12 m）164 / 183 s、L4 **vmax 46.8 m/s**、thr>0.9 **0.6%**、刹车 >0.1 仅 6.3%。
  ⇒ 丢的 50–75 s/圈是"排队"不是 pace；全场 41 次 overtake 我方仅 4 次、**全在起步 21 s 内**，之后 555 s 零次。
- **v78 未验**（判定窗 = 平台判干的正赛，本场湿、`pit()` 未被触达）；**v77 仍 0/1**（damp 排位窗；本场 w≥0.5 ⇒ 两版等价）。
- **"连续 3 场 ≤0" 触发但不动作**：A 自 r180 无干样本可测 ⇒ "A 没变快"不可证；三场失分归因 v77 惰性 / 平台 DSQ 规则 / 湿域交通锁，非版本退化；回滚 v78 重开 DSQ、回滚 v77 重开 damp 无效圈。
  **升级条件**：下一场平台判干的正赛 A 未变快且净 ≤0 ⇒ 回滚 v76（`agent_v74_wetbmargin_snapshot.py`，md5 `8d3dd6cc`）。
- **记账**：`agent.py` md5 `d3cffc67`（= v78）未动、selftest 未跑（无代码改动）、used **4/5**、lock null、whoami 上轮已确认 Nugsu v78、t27/ea 仍 v3（`2b901b03`）。

## 1.19 第 185 轮（2026-12-09 20:50）· `f43f8e04` highland · A 不判 · B=DSQ · 发版 v78
- 排位 `121.199542`（= 干地纪录逐位第 3 次复现，但 `wet_peak 0.249972 ≠ 0`）；P6 → `finished 4`（559.677 s）→ t2116.12 `disqualified: dry_compound_requirement`。
- `cars[].pit_state` 全场恒 0 = 从未请求进站。两条缺陷：① `lap >= min(PIT_LAP, laps−2)` 比 pit 入口晚 9.4 s；② `DRY_PIT_MAX_WET 0.35` 取消闸不可逆 → `0.35–0.50` 死区。
- **v78 = `DRY_PIT_MAX_WET 0.35→0.50`**（A 级常数，单变量），bundle `eb14ef3a` / sha `151ec5b3` / number 78 / published；`_r185_ab.py` 8 场景 0 diff。

## 0.96 账号状态（最高优先）
| 账号 | 版本 | 说明 |
|---|---|---|
| **Nugsu**（迭代） | **v78** | 线上跑（= v77 + `DRY_PIT_MAX_WET 0.50`）；判定窗 = **下一场平台判干的正赛**（r186 湿 ⇒ 仍未验） |
| **t27 / ea**（冲分） | **v3**（= v73 源码，`2b901b03`） | 已 publish，**冻结**；禁止自动提交、禁止改它的代码（不许设 `AGX_ALLOW_T27=1`） |

## 2. 排队因子（按优先级；做完划线）
1. **#T-pass（B 级常数，本轮升第 1）** —— `passing_allowed` 的 `wetness < 0.50 → 0.80`。证据已量化（r186：湿域 576 s 零超车尝试、L4 vmax 46.8 m/s、thr>0.9 0.6%）。
   **必须先等平台判干的场次确认 A 不掉**；湿域只能吃"净变化 + 是否不再排队"两条。判据：湿赛净变化 ≥0 或 `gap_p50 < 20 m` 段时长占比下降。
2. **#P-lap（B 级）** —— 缺陷①：`lap >= min(PIT_LAP, laps_total−2)` 门槛提前一格（或 s>6000 预判）。须单发，先等 v78 至少 1 个干场样本证明 0.50 不误伤。
3. **#N6 `BRAKE_ELLIPSE_MAX_WET 0.05 → 1.00`（A 级）** —— r173 实测只兑现 38%；干地验惰性后落版。
4. **#F-start** —— 起步 12 s 内接触（r186 起步 3 s 内 2 次）。权重低。
5. **#W-line**：parkland s≈5300 / crossover s≈5245、2750 / highland s≈2900、6600 —— 零余量弯（C 级）。
6. **#steer / #L** 满舵自锁；**#N4** 湿带发夹超包线；**#B3** 刹车剖面（封盘）；**#S-launch** 只登记。
7. **#T-障碍（新，只登记）** —— seat5 damage 退赛后 `s=573` 全场静止不动，我们每圈必经、本场 3 次撞上；是否值得做绕行待人工裁。
8. ~~#P-pit `PIT_LAP 2→0`~~ 永久封盘（r179 DSQ）；**配重观察**（我方恒 40 kg，但 r185 冠军亦 40 kg ⇒ 非绝对门槛）只登记不动。

## 3. 判据与口径（唯一）
- **A**：`python tools/objective_kpi.py --update` → 干地排位秒数，纪录 **park 91.851 / cros 105.351 / high 121.200**（±0.02 s）。
  口径：`wet_peak == 0` 且 valid。**干地断档 6 场（r181–r186）**，最后干样本 r180 `25e570e6` 105.351。
- **B**：净变化 = 完赛位 − 发车位（全环境都算）；连续 **3** 场 ≤0 且 A 未变快 → 判退化回滚。**DSQ / DNF 记 0 分，不折成名次差**。
  序列 **+8/+3/+5/DNF/+3/+2/+2/0/DSQ/+3/+4/+2/−2/DSQ/−5**（r186）；**已触发连续 3 场 ≤0，升级条件见 §1.20**。
- **逐车窗口是判天气的唯一手段**；表头/`agx_replay` 的 `conditions` 已 8 次反证。
- **干地正赛必须换化合物**（r179）；湿/半湿豁免（r181–r186 七次验证）。
- **限时赛**（r186）：`finish position` 按**总耗时**排，跑少圈的对手可能排在我们前面；勿按圈数推名次。
- rating / rank / 领奖台 **不作** 提交或回滚理由。现状：r186 before 值未记录（`participants[].rating_change` 有，看板仅写一句）。
- 提交闸门（ROUND §5）：无干地样本 → 只采集；唯一例外是 `off_track ≥1` / `damage` 的硬回滚。

## 4. 工具与坑
- 1 块 ≈ **5.35–5.65 s**；整场 3 并发 5–16 min，`tail` 中途不出字属正常；末尾块连续 404 属正常（r186 从 356 起恒 404）。
- **`public_events` 只能走 `agx_replay.load`**（直连 `recordings/<mid>/replay/streams/public_events` 必 404）；首次 ~7 min、二次命中服务端缓存 ~20 s。
- `agx_bundle.py` 无 `check`：admission 用 `bundles`（`items[0].admission` / `number`）。
- 帧字段：`g_lat` / `tyre_wear` 偶为 list（取 `[0]`）；`s` 偶为 str；一律 `num()` 兜底。
- `qualifying_lap` 圈时字段是 `lap_time_s`；`valid`/`reason` 在 `payload`。
- 我方席位：`matches?game_id=racing&limit=50&offset=k`（k=0,50）+ `participants[].is_mine`；本场 seat 6。
- `grid` 事件的 `payload.order` 才是发车序（座位号列表）；`lap` 是已完成圈数，限时赛会停在 4。
- **`g_long` 与速度差分不可信**；横向结论只用 `g_lat` + `steer` + 帧内 `v`。
- **lapsim 判不了进站**（`pit()` 非 race 阶段直接 return）⇒ 进站改动只能逐 tick 观测桩（`_r178_ab.py` / `_r185_ab.py`）。
- `bash heredoc` 本机引号/反引号会炸 ⇒ 长文本先 `Write` 落盘再 `cat 文件 >> 目标`。
