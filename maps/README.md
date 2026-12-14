# 地图（racing maps）

三条赛道的官方地图，2026-12 版。**二进制 `.npz` 是给 `agent.py` 的 `init(context)` 用的**
（`weights/*.mapdata.npz`，`allow_pickle=False` 可读）。

| 文件 | sha256 |
|---|---|
| `parkland.mapdata.npz` | 9ae1304ebeb6ced64951889606826d417d780f09ccdc6f0b2595adf262d7a1eb |
| `crossover.mapdata.npz` | 89e839b71c9517c67ab3ff5f201443a95b7946c9c63ef81c1e7351df3f4e4327 |
| `highland.mapdata.npz` | 75264647c236f5123421877a5e9b5e334aad768955bd0329da8773ca73902077 |

## 在哪里

| 形式 | 路径 | 说明 |
|---|---|---|
| `.npz`（机器读） | `kit_202612/data/racing-*.mapdata.npz` | 官方工具包内，与候选提交里的 `weights/` **逐字节相同** |
| `.json`（人读 / 还原） | `kit_202612/data/racing-*.mapdata.json` · 旧版另存 `simulator/docs/kit_20261113/` | 可用 `kit_202612/tools/read_map.py` 在两者间转换 |
| 候选自带副本 | `submissions/2026-12-14_external-v123/weights/` | 让该候选可直接 `pack.py` 打包，不改仓库其它位置 |

`npz` 的键：`centerline`（每赛道 2898 / 2902 / 3500 个采样点 × 10 列）、`centerline_columns_utf8`、
`structure_utf8`、`track_length_m`、`b` / `i` / `f`（几何粗数组，`f[0]` = 赛道长度）。

> 注意：赛道 id 与长度 —— parkland 5795.843、crossover 5803.167、highland 6999.367（米）。
> 任何按长度识别赛道的逻辑，容差不要超过 ±0.5 m。
