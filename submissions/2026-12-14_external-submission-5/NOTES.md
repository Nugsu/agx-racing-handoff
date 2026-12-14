# 外部候选 submission (5) · 2026-12-14

> 状态：**未评估、未上线**。本目录只是收件存档。

## 1. 来源

| 项 | 值 |
|---|---|
| 原始文件 | `Z://BrowerDownload//submission (5).zip` |
| zip sha256 | `1a79e3496068fb9130ecc49d93106469c0c96236effe8ad44ca33e2259dd0ba1` |
| 大小 | 2.3 MB |
| 内容 | 5 个条目：`agent.py` / `design.json` / `weights/*.npz` ×3 |

## 2. 文件与哈希

| 文件 | 字节 | sha256 |
|---|---|---|
| `agent.py` | 55912 | `6ca46613cd2218b7152b9ba82ee7168feccde3b3079f542a76314662884848db` |
| `design.json` | 1062 | `33d3908dd7c30424688130b3652428b6f50b108c694da1e8fd8847e7a926de22` |
| `weights/racing-crossover.mapdata.npz` | 940607 | `89e839b71c9517c67ab3ff5f201443a95b7946c9c63ef81c1e7351df3f4e4327` |
| `weights/racing-highland.mapdata.npz` | 1082783 | `75264647c236f5123421877a5e9b5e334aad768955bd0329da8773ca73902077` |
| `weights/racing-parkland.mapdata.npz` | 839716 | `9ae1304ebeb6ced64951889606826d417d780f09ccdc6f0b2595adf262d7a1eb` |
| `submission-5.zip` | 2320019 | `1a79e3496068fb9130ecc49d93106469c0c96236effe8ad44ca33e2259dd0ba1` |

`weights/racing-*.mapdata.npz` 的键是 `centerline`（2902/3500/2898 点）、`centerline_columns_utf8`、
`structure_utf8`、`track_length_m`、`b` / `i` / `f`（`f` 为长度 74012–96190 的 float64 数组，
首元素 = 赛道长度）。看起来是把地图数据打进包里，供 `init(context)` 读 `weights_dir` 用。

## 3. 血统判断（重要）

`agent.py` 的注释引用了 **v62 / v83 / v123**（例如 `BRAKE_ACCEL = 20.00`、`ATTACK_MARGIN = 0.90`、
`WET_LATERAL_LOSS = 0.12` 标注 "v83"），而线上是 **v81** —— 即**这份代码是从我们的公开交接包分叉、
由外部继续迭代出来的**（同一个 v1 架构：曲率包线 + 车道检查 + 天气感知进站，力模型 + ERS 四档）。

它改的三个常数，正是我们自己历史上撞过墙的三处：

| 常数 | 我们线上 v81 | 这份 |
|---|---|---|
| `LATERAL_ACCEL` | 21 | **24** |
| `BRAKE_ACCEL` | 16 | **20** |
| `ATTACK_MARGIN` | 0.45 | **0.90**（注释说 0.45 对 15 m 预览网格太晚） |

## 4. 设定差异（vs 我们线上 design.json）

| 项 | 我们 | 这份 |
|---|---|---|
| 前翼/尾翼 | `{"front_wing": 25.0, "rear_wing": 20.0}` | `{"front_wing": 25.0, "rear_wing": 20.0}` |
| 离地间隙 mm | `{"front": 40, "rear": 75}` | `{"front": 28, "rear": 78}` |
| 配重 kg | `40` | `40` |
| 散热开度 | `0.6` | `0.4` |
| 刹车导管 | `0.6` | `0.45` |
| 刹车前后比 | `59` | `58` |
| 前胎压 psi | `29` | `28` |
| 主减速比 | `5.4` | `5.4` |

## 5. 安全检查（发布前做的）

- `agent.py` 只 import `math` / `json` / `os` / `collections` / `numpy`，**无任何网络调用**（无 urllib/requests/socket）；
- 无 `ghp_`、cookie、csrf、密码、邮箱等串（全文扫过，唯一的 "token" 是字符串匹配变量名）；
- `weights/*.npz` 只含赛道几何与数值数组，`allow_pickle=False` 可读。

## 6. 接受前必须做的（别直接提交）

1. **平台 bundle 是否接受 `weights/`**：我们的 `agx_bundle.py` 只打 `agent.py` + `design.json`，
   要带 weights 必须先确认合同允许、并改打包脚本（kit 的 `tools/pack.py` 支持）；
2. **三项常数逐项验证**：`LATERAL 24` / `BRAKE 20` / `ATTACK_MARGIN 0.90` 在我们自己的历史里
   分别是 v16 / v10·v12·v20 / —— 都出过事故；接受前用**干地排位秒数**（±0.02 s，1 场可判）+ 出界计数验证；
3. **设定改动**（散热 0.6→0.4、刹车导管 0.6→0.45、离地 40/75→28/78、前胎压 29→28）
   与我们近期统计的"冠军常用设定"方向不完全一致（冠军多为配重 20、前翼 30），需要离线扫一遍再定；
4. 先跑 `selftest.py`（我们线上是 21 组；这份自带的自检若版本不同，注意别把断言改回去）。

## 7. 版本号说明（2026-12-14 补记，重要）

本目录最初按 `ATTACK_MARGIN` 那行注释命名为 `external-v123`，**这个标签不准确**：

- 这份 `agent.py` 全文出现的**最大版本号是 v124**（v123 只是 `ATTACK_MARGIN 0.45 → 0.90` 的修改注释）；
- 提供方（Gemini 侧）口头称 **v135**，但文件中**没有任何 v135 字样**；
- 因此目录改名 **`external-submission-5`**（与原始包名一致，不再猜版本）。若确有 v135，请补传该文件，
  我们以文件为准、不以上述编号为准。

判断代码新旧请用 `agent.py` 的 sha256（见第 2 节），不要用版本号。
