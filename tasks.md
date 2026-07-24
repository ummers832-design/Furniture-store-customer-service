# 家具门店智能客服 Demo — 任务清单

> 拆到可勾选的颗粒度。每条标 [P0/P1/P2] = 必做/最好做/可选。
> 验收用 ⌐⌐ 用户视角的具体问题。

---

## 阶段 0:项目骨架 [P0]

- [ ] 创建 `cs-demo/` 目录结构(backend / dify / web / docs)
- [ ] 写 `docker-compose.yml`,4 个服务:postgres / redis / dify / backend
- [ ] 写 `backend/Dockerfile`(基于 `python:3.11-slim`)
- [ ] 写 `backend/requirements.txt`:fastapi, uvicorn[standard], asyncpg, redis, httpx, pydantic-settings, jinja2
- [ ] 写 `.env.example`:DATABASE_URL / REDIS_URL / DIFY_API_URL / DIFY_API_KEY
- [ ] 写 `backend/app.py` 最简版本:`@app.get("/")` 返回 `{"status":"ok"}`
- [ ] 写 `README.md` 启动命令 5 行
- [ ] **验收**:`docker compose up -d && curl http://localhost:8000/` 拿到 200

---

## 阶段 1:Postgres 数据层 [P0]

- [ ] `backend/db.py` — asyncpg 连接池
- [ ] `backend/schema.sql` — 5 张表 DDL(members/orders/conversations/feedback/tickets)
- [ ] 启动时自动执行 schema(init container 或 backend startup)
- [ ] `backend/seed.py` — 灌种:
  - 3 个会员(覆盖普通/金卡/钻石)
  - 8 个订单(覆盖已下单/生产中/已发货/配送中/已签收/已取消 + 沙发/床/餐桌/柜子 4 品类)
- [ ] `POST /admin/seed` — TRUNCATE 全部表 + 重新灌种
- [ ] **验收**:`docker exec -it postgres psql ...` 能 `SELECT * FROM members;` 看到 3 条

---

## 阶段 2:Redis 客户端 [P0]

- [ ] `backend/redis_client.py` — redis.asyncio
- [ ] 5 个方法:`get_ctx(user_id)` / `set_ctx(user_id, ctx)` / `incr_rl(user_id, limit=20)` / `get_hot(qhash)` / `set_hot(qhash, answer)`
- [ ] `GET /admin/ping` — 同时打 PG 和 Redis,返回两边状态
- [ ] **验收**:`curl /admin/ping` 返回 `{"pg":"ok","redis":"ok"}`

---

## 阶段 3:Dify 工作流 [P0]

- [ ] `dify/knowledge/faq/` 写 10 篇 Markdown:
  - [ ] 01-品牌介绍.md
  - [ ] 02-门店地址营业时间.md
  - [ ] 03-服务流程.md
  - [ ] 04-沙发品类与价格.md
  - [ ] 05-床品类与材质.md
  - [ ] 06-定制柜计价规则.md
  - [ ] 07-实木家具保养.md
  - [ ] 08-布艺沙发清洁.md
  - [ ] 09-退换货政策.md
  - [ ] 10-保修与售后.md
- [ ] `dify/import_kb.py` — 调 Dify API 建 `furniture_faq` 数据集 + 上传 10 篇
- [ ] 在 Dify Web UI 手工配工作流 `furniture_cs_main`(spec §5):
  - [ ] 开始节点
  - [ ] LLM 意图分类(5 类 + few-shot)
  - [ ] IF/ELSE 分支
  - [ ] consult → Knowledge Retrieval + LLM
  - [ ] order / member / complain / chitchat 各自 LLM 节点
  - [ ] 结束节点输出 answer + intent
- [ ] 导出工作流 DSL 到 `dify/workflow_dsl.yml`(可选,便于重置)
- [ ] `backend/dify_client.py` — `classify_intent()` + `generate_answer()`
- [ ] **验收**:用 curl 直接打 Dify API,5 类问题各返回正确 intent

---

## 阶段 4:核心 Chat 路由 [P0]

- [ ] `backend/routes/chat.py`:
  - [ ] `ChatRequest`/`ChatResponse` Pydantic 模型
  - [ ] 限流:超 20/min 返回 429
  - [ ] Redis 上下文:读最近 5 轮,作为 Dify 入参
  - [ ] Redis 热点:同问题 10 分钟内命中直接返回
  - [ ] 调 Dify 分类意图
  - [ ] 5 类意图分支:
    - [ ] consult → 调 Dify 知识库(不二次调)
    - [ ] order → SELECT * FROM orders WHERE member_id=? → 调 Dify(带订单数据)
    - [ ] member → SELECT * FROM members → 调 Dify(带会员数据)
    - [ ] complain → INSERT INTO tickets → 调 Dify(固定安抚 prompt)
    - [ ] chitchat → 调 Dify(固定闲聊 prompt)
  - [ ] 写 PG:user 消息 1 条 + assistant 回答 1 条
  - [ ] 写 Redis:更新上下文 + 写热点缓存
  - [ ] 返回 `{answer, intent, latency_ms, cached, session_id}`
- [ ] **验收问题清单**(每个都要跑通):

  | 意图 | 测试问题 | 期望 |
  |---|---|---|
  | consult | "你们有什么风格的沙发?" | 走知识库,回答涉及沙发风格 |
  | order | "我买的餐桌什么时候发货?" | 引用具体订单号和发货状态 |
  | member | "我是金卡会员有什么权益?" | 提到金卡权益 |
  | complain | "我买的柜子有划痕怎么办" | 同情 + 提到已开工单 |
  | chitchat | "你好" | 友好打招呼 |

- [ ] **二次问同问题**:"再问一次沙发" → `cached: true`,响应时间 < 50ms

---

## 阶段 5:Feedback + 管理接口 [P0]

- [x] `POST /feedback` — 写 feedback 表(rating 1..5)
- [x] `GET /admin/sessions?limit=20&range=&intent=&user=&q=` — 返回最近会话列表(JOIN 最后消息 + 反馈,可选筛选)
- [x] `GET /admin/stats?range=&intent=&user=` — 返回:
  - `total_sessions`(按 session_id 去重)
  - `total_feedbacks`
  - `positive_rate` = (rating ≥ 4) / 总反馈
  - `intent_dist` = 各意图计数 dict
  - `today_sessions`(不受筛选影响)
- [x] `GET /admin/session/{id}` — 会话详情(messages + tickets + feedbacks)
- [x] `GET /admin/tickets?status=` — 工单列表 + `stats:{open,handling,closed,total}`
- [x] `POST /admin/tickets/{id}/status` — 改工单状态
- [x] `GET /admin/hot-questions?limit=10` — 扫 Redis `cs:hot:*`,按 TTL 升序
- [x] `POST /admin/clear-context` — 删 Redis `cs:ctx:{user_id}`
- [x] `GET /admin/feedback-aggregate?session_id=` — 聚合每 conv 的反馈分布
- [x] `POST /admin/seed` — TRUNCATE + 重新灌种
- [x] **schema 自动迁移**:feedback.rating 从 `IN(1,-1)` 升级到 `BETWEEN 1 AND 5`,启动时 `init_pool` 跑 `UPDATE → DROP → ADD CONSTRAINT`
- [x] **验收**:`/admin/stats`、`/admin/sessions`、`/admin/tickets`、`/admin/hot-questions`、`/admin/clear-context` 全部 200

---

## 阶段 6:Web 端 [P0/P1 混合]

> **整文件重写**(每个 1000+ 行,内联 CSS+JS),不再拆 `chat.js` / `admin.js`。

### 6.1 `web/chat.html`

- [x] 头部真连 `/admin/ping`(8 秒一次),绿点 + `PG · Redis ok`;杀 uvicorn 后由绿变红,进程起来后自动恢复
- [x] 副标题实时统计:`👤 demo-user · 本会话 N 问 · 平均 Xms`
- [x] 6 个快捷 chips 按 `data-tag="consult/order/member/complain/chitchat/cache"` 上色(紫/绿/橙/红/紫蓝/黄)
- [x] 输入区:textarea 自适应撑高 + Enter 发 / Shift+Enter 换行 + 键盘提示
- [x] 🗑 清空按钮 + 二次确认 modal
  - [x] 真删后端 Redis `cs:ctx:{user_id}` (`/admin/clear-context`)
  - [x] 前端 reset sessionId + 重新发"已开始新会话"欢迎
- [x] 渐变头像 + 气泡顶部徽章组(`🎯 consult` / `⚡ 热点缓存` / `🎫 已开工单` / `⚡ 快速`)
- [x] 流式打字机(1 字 / 30ms + 闪烁光标,自动滚动到底部)
- [x] **5 档 emoji 评分**:😡 🤨 😐 🙂 🤩(行内点击,即视觉反馈 + toast 确认 + 后端落库)
- [x] 💬 留言弹窗(黄色风格 textarea + 提交/取消,rating 默认 3)
- [x] **累计点赞徽章**(调 `/admin/feedback-aggregate`):
  - [x] avg ≥ 4.5:`🤩 N/M 觉得非常有帮助` 绿色
  - [x] avg ≥ 3.5:`🙂 N/M 觉得有帮助` 绿色
  - [x] avg ≥ 2.5:`😐 N 人评分,中等` 橙色
  - [x] avg < 2.5:`🤨 N 人认为不准` 红色
- [x] 📋 复制按钮(navigator.clipboard + execCommand fallback,user gesture only)
- [x] **附件卡片 `data.cards`**:
  - [x] 当 `generate_answer` 返回 cards 时,bubble 末尾渲染 ≤ 3 张 link-card(渐变缩略图 + 标题 + 副标题 + chip)
  - [x] `wechat:` URL 点击复制微信号 + toast
  - [x] 命中缓存同时带回 cards(写入 Redis payload)
- [x] 消息入场动画(msgIn:opacity + translateY)
- [x] 验收:浏览器 `http://localhost:8000/` 能开聊 + 5 类意图 + 复测缓存 + 看图附件卡片 + 暗色模式记忆

### 6.2 `web/admin.html`

- [x] 顶部 6 元素(标题 / ping / 重置 / 主题切换 / 管理链接 / 实时刷新)
- [x] 暗色/亮色主题切换 + localStorage 记忆
- [x] 筛选条(4 类联动 5 卡片 + 意图条 + 会话表):
  - [x] 时间 pills(全部/今天/7d/30d)
  - [x] 意图多选 chips(5 色)
  - [x] 用户输入框
  - [x] 关键词输入框(`<mark class="msg-mark">` 黄色高亮命中)
- [x] **5 卡片视觉升级**:
  - [x] 每张卡片独立渐变数字(c1 紫 / c2 青绿 / c3 橙 / c4 青蓝 / c5 粉)
  - [x] 数字字号 30px + line-height 1.15
  - [x] 左侧 5px 渐变侧条 + box-shadow 浮起
  - [x] icon 进 28×28 圆角盒(head:icon + label 结构)
  - [x] 每张卡片底部 sparkline(本地缓存最近 20 次刷新值画折线)
  - [x] 周环比 trend chip(↑ +X% / ↓ Y% / → 持平,本地缓存对比)
  - [x] 数字变化时 flash 高亮
- [x] 左面板 tabs:意图分布 / 🔥 热门问题(扫 Redis) / 📋 工单状态
- [x] 右面板 tabs:💬 会话 / 🎫 工单(可改状态 select)
- [x] 关键词搜索 `<mark class="msg-mark">` 黄色高亮
- [x] **会话详情抽屉**:
  - [x] 右侧 translateX 滑入,560px 宽
  - [x] 完整对话气泡流(`bubble-text` + 流式打字后的最终 text)
  - [x] 关联工单卡片(描述 + 状态徽章 + 时间)
  - [x] 元信息块(user_id / started_at / last_at / msg_count)
  - [x] Esc / 点遮罩关闭
- [x] 工单面板:每行内 select 改状态(open/handling/closed),即 toast
- [x] 热门问题榜:🥇🥈🥉 金银铜牌 + 剩余分钟
- [x] **验收**:浏览器 `http://localhost:8000/admin` 能看 5 卡片 + 抽屉详情 + 工单面板 + 主题切换 + sparkline 可见

---

## 阶段 7:Demo 演示数据 [P1]

- [ ] backend startup hook:检测到空库时,自动模拟 5 次对话(覆盖 5 类意图)
- [ ] README 写"5 个演示问题",用户复制粘贴即可
- [ ] **验收**:`docker compose down -v && docker compose up -d` 后,直接打开 `/admin` 就有人气

---

## 演示问题清单(写到 README)

```
# 复制粘贴到聊天框(全部按 5 类意图 + 看图 + 复测):

1. 你们有什么风格的沙发?                # consult
2. 我买的餐桌什么时候发货?               # order
3. 我是金卡会员有什么权益?              # member
4. 我买的柜子有划痕怎么办                # complain → 自动开工单
5. 你好                                 # chitchat
6. 再问一次沙发                         # 命中热点缓存(⚡ 徽章 < 50ms)
7. 有具体的实物图片嘛?                    # 触发 3 张附件卡片(门店实景 / 产品手册 / 工艺视频)
8. 你好                                   # 二次问 chitchat 走缓存路径

# 评分演示:
- 点客服气泡底部 5 个 emoji(😡 🤨 😐 🙂 🤩)→ 看累计徽章(🤩/🙂/😐/🤨)颜色变化
- 点 💬 留言 → 提交留言
- 点 📋 复制答案

# 后台演示(打开 /admin):
- 切换 🌙 暗色模式
- 时间 pills (全部/今天/7d/30d) 切;意图 chips 多选
- 输入关键词(比如 "沙发")看黄色高亮
- 点会话行 → 抽屉滑出看完整对话 + 工单卡片
- 切 🎫 工单 tab → 改状态 select → toast
- 切 🔥 热门问题 → 看金银铜牌 + 倒计时
- 切 📋 工单状态 → 看 open/handling/closed 三档比例
```

---

## P2(可选,跑通 P0+P1 再考虑)

- [ ] 多轮对话 demo:在聊完"沙发"后,问"那个多少钱" → mock_llm 借助 Redis 上下文理解"那个"指沙发
- [ ] 知识库更新 webhook:改了 `dify/knowledge/faq/*.md` 自动重灌
- [ ] 简单单元测试:每条路由至少 1 个 happy path
- [ ] GitHub Actions CI:lint + test
- [ ] docker-compose 加个 `pgadmin` 服务方便看库
- [ ] mock_llm 真正的 LLM 切换(目前是关键词 + 模板,接 Dify 时把 import 替换为 `dify_client`)

---

## 任务依赖图

```
0.骨架
  └→ 1.PG
       └→ 2.Redis
            └→ 3.Dify(跳过 — mock_llm 替代)
                 └→ 4.Chat 路由  ← 核心
                      ├→ 5.管理(后端 9 个 admin 接口 + schema 自动迁移)
                      └→ 6.Web(整文件 chat.html + admin.html)
                           └→ 7.演示数据
```

**阶段 3 跳过**(mock_llm 同形替代);所有其它阶段完成。

---

## 状态追踪

每完成一个阶段,把这个文件开头的进度条更新一下:

```
进度: [▓▓▓▓▓▓▓▓░░] 6/7(阶段 3 跳过;6/7 完成的有效阶段)
```

完成时:`[▓▓▓▓▓▓▓▓▓▓] 7/7` 之类。
