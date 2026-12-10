# 账号与认证（不含任何凭据本体）

> 凭据（cookie / csrf / 密码）**不在本包内**。需要凭据时由项目所有者单独提供，或按下面的方式重新登录。

## 1. 两个账号

| 用途 | username | display_name | agent id | 会话文件 |
|---|---|---|---|---|
| **迭代号** | `Nugsu` | `Nugsu` | `2063d1e4-f506-48b8-bb91-0e928829d6a8` | `.agx_cookies.txt` / `.agx_csrf.json` |
| **小组冲分号** | `t27` | `ea` | `0f27df2b-e7bd-4aa2-ad8e-2bab97ca95ea` | `.agx_cookies_t27.txt` / `.agx_csrf_t27.json` |

赛事（公开赛，唯一允许操作的对象）：

```
competition id   1eb91364-950b-5725-aa4b-3501b16860ec   (多人赛车 / Multiplayer Racing)
game_id          racing
rules_version    rsi-racing-4.4
```

两个账号当前版本：

- **Nugsu = v78**（迭代中）
- **t27 / ea = v3**（= v73 源码，冻结）

## 2. 账号红线

- 所有日常提交、A/B、回滚 **只在 Nugsu**。
- **t27/ea 冻结**：禁止自动提交。只有人工在 Nugsu 验证过 ≥3 场、且干地秒数与净变化都不差于基线，
  才手动推一版（`AGX_AID=0f27df2b-... AGX_ALLOW_T27=1`）。
- `agx_bundle.py` 已内置硬拦截：
  - AID 指向 t27 且未设 `AGX_ALLOW_T27=1` → `upload` / `publish` 直接报错退出；
  - 未知 AID → 直接拒绝。
  - 提交前自检：`python agx_bundle.py whoami`，必须看到 `(Nugsu 迭代号)` 与 `entry : Nugsu v..`。

## 3. 认证方式（两条路）

**A. 邮箱验证码（Nugsu 用这条，本季实测可用）**

```
POST /api/v1/auth/email/code   {"email": "...", "purpose": "login"}
  → 202 {"token": "...", "expires_in": 600}
POST /api/v1/auth/email/login  {"token": "...", "code": "<6 位>"}
  → 200 {"user": {...}, "csrf_token": "..."}      # cookie 自动下发
GET  /api/v1/auth/session      → {"user": {...}, "csrf_token": ...}
```
- `rsi_session` 有效期约 7 天；过期后所有写接口返回
  `401 {"detail":"请先登录或提供账号 API key"}`，表现为"能看比赛、不能提交"。
- 恢复只需邮箱收码，不需要在电脑上操作。

**B. 用户名 + 密码（t27 首次登录用的这条）**

```
POST /api/v1/auth/login  {"username": "...", "password": "..."}
  → 200 {"user": {...}, "csrf_token": "..."}
```
密码由项目所有者单独提供，**不要写进任何文件、不要打进包里**。

**C. API Key（平台支持，未启用）**

`Authorization: Bearer <key>` 会被识别（用假 key 会返回"无效的账号 API key"）。
若账号设置里能生成，这条路不会过期，比 cookie 稳。

## 4. 首次接入一个新号的完整流程（2026-12-07 实测）

```
POST /auth/login                                         → 拿到 cookie + csrf（后者存在响应体里）
POST /python-submissions/agents        {"game_id":"racing"}        → 201 agent id（**只传 game_id，别传 name**）
POST /python-submissions/competitions/{cid}/registration {"agent_id": ...}  → 201 registered
POST /python-submissions/agents/{aid}/bundles  (raw ZIP: agent.py + design.json)  → admission passed
POST /python-submissions/bundles/{bid}/publish                    → 200，entry 变 version 1
```

注意：`POST /python-submissions/agents` 若带 `name` 字段会 422（该接口不接 name）。

## 5. 绝对不要外发的东西

- `.agx_cookies.txt` / `.agx_cookies_t27.txt`
- `.agx_csrf.json` / `.agx_csrf_t27.json`
- `.agx_code_token.json`（含邮箱与登录 token）
- 账号密码

这三个 cookie/token 文件等于账号密码，**任何分发包都要剔除**（本包的构建脚本已按扩展名过滤）。
