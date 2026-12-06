# BioGuessr（生物版图寻）

看物种照片，猜它的分类；按玩家猜测与正确答案的最近公共祖先（LCA）计分。

纯静态页面，无需自建服务器；账号、云存档和在线匹配走 Supabase（REST + RPC），游戏数据也可以只存浏览器 localStorage。

## 快速开始

直接用浏览器打开 `index.html` 即可。如果浏览器限制本地文件，也可以起一个静态服务器：

```bash
python -m http.server 8000
# 然后访问 http://localhost:8000
```

## 目录

```
index.html          主菜单
guess.html          单人 / 每日挑战 / 通用答题页
duo.html            双人同屏（血量、结算树、大图）
online.html         在线匹配（大厅 + 对局）
party.html          派对（邀请好友对战的大厅）
gacha.html          抽卡（生态币、整卡金光）
codex.html          图鉴（等级、边框、解锁进度）
profile.html        个人中心（积分、生态币、签到、装备）
profile.html        个人中心 / 图鉴 / 对局记录 / 好友
admin.html          管理后台（开发者/管理员）
export.html         导出动态新增的属

supabase/
  schema.sql        云存档 + 用户表 + 生态币 RPC
  online.sql        在线匹配表与 RPC
  party.sql         派对邀请房间表与 RPC

data/
  tree.js           游戏用分类树 + 物种（构建产物）
  species.json      题库物种列表
  taxonomy.json     界→属 backbone
  taxonomy_cache.json  爬 backbone 的断点缓存（可删）
  codex.js          图鉴数据
  codex_species.json 图鉴物种源列表
  coins.js          生态币 / 签到
  collection.js     碎片 / 等级
  gacha_rates.js    抽卡概率表（可扩展等级）
  name_sort.js      拼音首字母排序
  protected.js      保护物种发光 + 碎片奖励
  tree_ext.js       动态加载空科的属
  cloud_config.js   Supabase 地址与 Publishable key
  cloud.js          Supabase REST 云同步客户端

assets/images/      题库图片 + manifest.json
assets/codex/       图鉴兜底小图 + manifest.json

tools/              数据构建脚本（见下）
```

## 题库流水线

### 推荐入口：download_plus.py

按“属”批量建库，避免逐物种查询；下载完成后自动增量建树。

```bash
# 随机挑 3 个属，每属最多 2 个种，每种 2 张图
python tools/download_plus.py --random-genera 3 --per-genus 2

# 指定属
python tools/download_plus.py --genera "Lutra,Martes,Meles"

# 从文件读属名（每行一个）
python tools/download_plus.py --genera-file genera.txt

# 只预览，不下载不写文件
python tools/download_plus.py --genera "Lutra" --dry-run
```

也可以双击 `download_plus.bat`（默认随机 3 个属、每属 2 种）。

它会做这些事：

1. 解析属名（优先用 `taxonomy.json` 里的属 id，没有再查 iNat）
2. 一次 `/taxa?parent_id=<属>` 拿到该属全部物种
3. 按观测数从高到低选前 `--per-genus` 个
4. 只保留 CC0 / CC BY / CC BY-SA 图片
5. 并发下载图片（默认 4 线程）
6. 每成功一个物种就原子写入：
   - `data/species.json`
   - `assets/images/manifest.json`
   - `data/species_candidates.json`（进度）
7. 结束后自动增量建树，写入 `data/tree.js`

### 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--genera` | – | 逗号分隔的属名 |
| `--genera-file` | – | 每行一个属名的文件 |
| `--random-genera` | 0 | 随机选 N 个属 |
| `--per-genus` | 2 | 每个属取几个种 |
| `--min-obs` | 30 | 物种最低观测数 |
| `--count` | 2 | 每个物种下载几张图 |
| `--size` | medium | large / medium / small |
| `--workers` | 4 | 图片并发下载数 |
| `--rate` | 1.5 | API 每秒请求数 |
| `--limit` | 0 | 本次最多新增几个物种（0 = 不限） |
| `--dry-run` | – | 只预览 |
| `--retry-failed` | – | 重试之前失败的物种 |
| `--no-build` | – | 不自动建树 |

### 断点续跑

进度记录在 `data/species_candidates.json`：

- `done`：已成功，后续跳过
- `failed`：无授权图 / 下载失败，默认跳过；加 `--retry-failed` 重试

中断后直接重新运行同一条命令即可。

### 建树是增量的

`build_tree.py` 默认读取现有 `data/tree.js`：

- 已有物种直接保留，不再查询
- 新物种的属已在树里 → 0 次 API 调用
- 属不在树里 → 只查一次该属的祖先链

只有需要从 backbone 完全重建时才用：

```bash
python tools/build_tree.py --full
```

## 其他工具

| 脚本 | 用途 |
|---|---|
| `tools/fetch_pool.py` | 给“已有物种”补图（如保护物种补到 3 张） |
| `tools/build_tree.py` | 增量建树；`--full` 全量重建 |
| `tools/build_taxonomy.py` | 重建界→属 backbone（很慢，通常不需要） |
| `tools/fetch_codex.py` | 下载图鉴图片 |
| `tools/build_codex.py` | 从图鉴 manifest 生成 `data/codex.js` |
| `tools/sync_tree_images.py` | 只更新图片路径，不重建树 |
| `tools/upgrade_codex_images.py` | 把图鉴卡面换成题库高清图 |
| `tools/merge_tree_ext.py` | 把 `export.html` 导出的动态属并进正式树 |

## 常用任务

**加新物种**

```bash
python tools/download_plus.py --genera "Lutra" --per-genus 2
```

**给已有物种补图**

```bash
python tools/fetch_pool.py --count 3 --size medium
```

**只更新图片路径（不重建树）**

```bash
python tools/sync_tree_images.py
```

**图鉴换高清图**

```bash
python tools/upgrade_codex_images.py
```

## 难度与简单模式

除每日挑战外，单人、双人、在线在开始前都会弹出难度选择：

- **简单版**：8 选 1，答对 1000 分、答错 0 分；5 秒内满分，30 秒线性衰减到一半
- **困难版**：当前分类树逐级选择；生态币奖励 +100
- 简单版生态币 +50；每日挑战固定困难，奖励规则不变
- 单人和双人会在图片加载完成后才开始计时；在线会等双方图片都加载完成再开始计时

## 管理后台

1. 在 **SQL Editor** 运行 [supabase/admin.sql](supabase/admin.sql)
2. UID `10000001` 自动设为 **开发者（dev）**
3. 个人中心会出现「管理后台」入口（dev/admin 可见）
4. 开发者可以任命其他用户为 **管理员（admin）**；管理员只读

`admin.sql` 还会按 `auth.users.created_at` 重排所有 UID：
- 开发者固定保留 `10000001`
- 其他用户从 `10000002` 开始按注册时间 +1 递增
- 最后把 `profile_uid_seq` 重置到当前最大值，保证新用户继续 +1

角色：

- `dev`：开发者，目前唯一权限是任命管理员
- `admin`：管理员，可查看用户列表
- `user`：普通用户

安全限制：

- 普通用户不能通过 API 改自己的 `role` 或 `uid`（触发器强制）
- 任命管理员只能由 dev 调用 RPC `appoint_admin`

## 保护物种

- 保护物种在答题中的权重是普通物种的 **8 倍**（约 31% 的题目会遇到保护物种）
- 20 个保护动物平均 **4.8 张**不同照片，18 个有 5 张；滇金丝猴 4 张、金斑喙凤蝶 3 张
- 21 个保护植物平均 **4.4 张**；稀有植物 2–4 张
- 全部使用不同照片，不再用同一张图裁剪
- 新增来源：
  - 金花茶：Wikimedia Commons / iNaturalist，CC0
  - 百山祖冷杉：Plant Lust / Raúl González Molina，CC BY-SA 3.0
  - 崖柏：GBIF / Royal Botanic Gardens, Kew，CC BY 4.0
  - 中华鲟等：Wikimedia Commons，CC BY / CC BY-SA
- 图片作者和许可证记录在 `assets/images/manifest.json`，游戏内显示在图片角落

补真实照片：

```bash
python tools/fetch_distinct_protected.py
python tools/sync_tree_images.py
```

## 抽卡概率

概率表在 `data/gacha_rates.js`，抽卡页右上角「概率表 / 抽卡记录」可查看实时统计。

| 结果 | 等级 | 概率 |
|---|---|---|
| 整卡 | 一级保护 | 0.35% |
| 整卡 | 二级保护 | 0.65% |
| 碎片 | 一级保护 | 34.65% |
| 碎片 | 二级保护 | 64.35% |

抽卡次数与各等级命中数记录在 `bioguessr_gacha_stats_v1`，可在弹窗里重置。

## 云同步（Supabase）

登录与云存档使用 Supabase 的 REST API，**不依赖任何 CDN**。

1. 在 [supabase.com](https://supabase.com) 创建免费项目
2. 打开 **SQL Editor**，运行 [supabase/schema.sql](supabase/schema.sql)
3. **Authentication → Providers → Email**：
   - 测试阶段可以关闭 **Confirm email**，注册后直接登录
   - 开启的话需要先点邮件里的确认链接
4. **Project Settings → API Keys**：
   - 新版 Supabase 的 **Publishable key**（`sb_publishable_...`）就是原来的 anon key
   - 也可以用 **View legacy API keys** 里的 **anon public**（`eyJ...`）
   - 复制后填到 [data/cloud_config.js](data/cloud_config.js)
5. 刷新 `profile.html`，用邮箱注册/登录

数据模型：`public.profiles` 一行一个用户，`state jsonb` 保存积分、生态币、碎片、装备、对局记录等快照；RLS 只允许用户读写自己的行。

每个用户还有 8 位数字 **UID**（`profiles.uid`，从 10000001 起），显示在个人中心，后续可作为好友/在线匹配的公开 ID。

- 首次登录：云端为空时，把当前浏览器的数据上传
- 之后登录：以云端为准，覆盖本地缓存
- 每次本地写入：1.2 秒防抖后同步到云端
- 多设备：最后写入者生效
- **生态币**：发放与消费直接走 RPC `add_coins` / `spend_coins`（见 schema.sql），不依赖防抖推送，关页面也不会丢

> `anon key` 是公开的，可以放在前端；**不要把 `service_role` key 放进网页**。

## 在线匹配

在线匹配使用 Supabase 的 RPC + 轮询（1.5 秒），不需要额外服务器。

1. 在 **SQL Editor** 运行 [supabase/online.sql](supabase/online.sql)
2. 双方都需要先登录
3. 两个浏览器/设备各登录一个账号，打开 `online.html`，点「开始匹配」
4. 匹配成功后在新标签页打开对局；血量归零（或 40 轮僵局上限）后结束

- 服务端负责选答案校验、算分、扣血、倍率，客户端只负责提交猜测
- 界面只显示自己的分类选择，但一直显示双方血量
- 结算显示双方答案路径
- 对局结束会自动写入对局记录（`mode: online`），和单人/双人/每日共享最近 5 局
- 匹配成功后会在新标签页打开 `online.html?match=<对局ID>`；对局页有「复制对局链接」，手滑关掉也能靠链接回来
- 每局直到一方血量归零才结束（40 轮为防僵局上限）
- 一方提交后，另一方有 15 秒倒计时，超时自动提交当前选择
- 结算后 8 秒自动进入下一题，不需要手动点击
- 所有模式都有分类/物种搜索框；选择器支持「首字母」和「观察量」两种排序
- 结算为树形图，展示我方、正确答案、对手三条路径；复盘也会保存这棵树
- 计分为轻微指数：界=100，之后按幂函数上升，属级命中=1000
- 第 4 轮开始伤害倍率 ×1.5，之后每轮 +0.5
- **ELO**：在线对局结束后按双方当前积分计算，K=32，积分范围 800–2400
- **卡牌加成**：装备卡等级之和作为伤害加成，只加到获胜方造成的伤害上
- **生态币**：在线失败/平局 +50，胜利 +100
- **匹配池**：优先匹配分数接近的对手；可接受分差从 ±80 开始，每等待 10 秒增加 20，最高 ±600
- **后台提醒**：匹配成功时如果页面不在前台，会尝试系统通知、闪烁标题和任务栏角标（取决于浏览器/系统权限）

## 派对对战

派对是「指定对手」的在线对局：主页点「派对」→ 选难度 → 在 `party.html` 里挑一个好友发出邀请，对方接受后直接进入和在线匹配同一套对局。

1. 先跑完 `schema.sql`、`online.sql`、`friends_daily.sql`，再在 **SQL Editor** 运行 [supabase/party.sql](supabase/party.sql)
2. 双方都需要先登录，并且**已经是好友**（个人中心 → 好友，按 UID 互加）
3. 一方打开 `party.html`（或主页「派对」），选难度，点好友后面的「邀请」
4. 另一方在同一页面「收到邀请」里点「接受」，浏览器会打开 `online.html?match=<对局ID>&party=1`

- 房间只是一层大厅对象：`party_invite` → `party_accept` 时由服务端建 `matches` 行，之后的选答案、算分、扣血、倍率、结算、ELO、生态币全部沿用在线匹配的 RPC，服务端权威
- 邀请 5 分钟有效，可随时取消；刷新页面会从 `party_outgoing` 恢复等待状态
- 派对对局和在线匹配共用对局记录（`mode: online`）与最近 5 局复盘
- 主页「派对」卡右上角会显示待接受的邀请数量（执行过 `party.sql` 才会出现）
- 只能邀请好友；对方或自己还有未结束的对局时，邀请/接受会被拒绝
- 新增 RPC：`party_invite` / `party_state` / `party_accept` / `party_decline` / `party_cancel` / `party_incoming` / `party_outgoing`

## 注意

- 图片只用 **CC0 / CC BY / CC BY-SA**；脚本会自动过滤
- `data/taxonomy_cache.json` 约 3.7MB，只是 backbone 的断点缓存；不打算重建 backbone 时可以删
- 大批量下载前建议先 `--dry-run` 看选题
- 改动数据前可先备份 `data/` 和 `assets/`

## 题库与保护物种

- 游戏题库默认只保留有中文名的物种；	ools/build_tree.py 默认跳过无中文名条目，可用 --allow-latin 关闭过滤。
- 图鉴二级保护动物/植物各 40 种，全部已进入匹配题库。
- 图鉴另有 10 种知名 IUCN 灭绝物种（渡渡鸟、旅鸽、大海雀、袋狼等），全部进入匹配题库。
