# 家具门店智能客服 Demo — 实施计划

> 把 spec 拆成可执行的阶段,每个阶段结束都能跑、能看、有产物。

---

## 阶段 0:项目骨架(15 min)

**目标**:空目录到 `docker compose up` 能起空服务,FastAPI 根路径返回 200。

1. 建目录 `cs-demo/{backend,dify/knowledge/faq,web}`
2. 写 `.env.example` — PG/Redis/Dify/Backend 的连接串
3. 写 `docker-compose.yml` — 4 个服务:`postgres`、`redis`、`dify`、`backend`
4. 写 `backend/Dockerfile` + `backend/requirements.txt`(fastapi, uvicorn, asyncpg, redis, httpx, pydantic-settings)
5. 写 `backend/app.py` — 最简 FastAPI,`GET /` 返回 `{"status":"ok"}`
6. 写 `README.md` — 5 行启动命令

**产物**:能 `curl http://localhost:8000/` 拿到 `{"status":"ok"}`

---

## 阶段 1:Postgres 数据层(30 min)

**目标**:数据库有 5 张表 + 种子数据,Python 能连上读写。

1. `backend/db.py` — asyncpg 连接池,从 `DATABASE_URL` 读
2. `backend/schema.sql` — 5 张表的 DDL(spec §4.1)
3. 启动时自动 `CREATE TABLE IF NOT EXISTS`(用 init SQL 或 backend 启动 hook)
4. `backend/seed.py` — 灌 3 个会员 + 8 个订单(覆盖所有状态/品类)
5. 写一个 `/admin/seed` 接口触发重置+灌种(spec §6)

**验收**:`docker exec -it postgres psql -U demo -d cs_demo` 能看到表和数据。

---

## 阶段 2:Redis 客户端 + 三个工具方法(20 min)

**目标**:`redis_client.py` 提供 `get_ctx / set_ctx / incr_rl / get_hot / set_hot` 5 个方法。

1. `backend/redis_client.py` — redis.asyncio,5 个封装方法
2. 单元自测:用 `redis://localhost:6379` 在 `app.py` startup 时打 `PING`

**验收**:`/admin/ping` 返回 `{"pg":"ok","redis":"ok"}`。

---

## 阶段 3:Dify 工作流(40 min)

> 决策点:**Dify 用 `langgenio/dify` 官方镜像还是社区 fork?**
> 答:用官方 `langgenio/dify-api:1.x` + `langgenio/dify-web:1.x` + postgres + redis 的官方 docker-compose(直接复用,demo 的 pg/redis 单独跑,这里走 Dify 自带的)。
>
> **不引入 Dify 的官方 docker-compose 进本项目** — 让 Dify 跑自己的 5432/6379,我们 demo 自己的 5433/6380。避免端口和数据冲突。

1. `dify/knowledge/faq/` 写 10 篇 Markdown(品牌/品类/保养/售后)
2. `dify/import_kb.py` — 启动后调用 Dify API 建数据集 + 灌文档
3. 工作流手工在 Dify Web UI 配(spec §5),导出 DSL 存到 `dify/workflow_dsl.yml`(可选)
4. `backend/dify_client.py` — 2 个方法:`classify_intent(message, ctx)` 和 `generate_answer(intent, message, ctx, business_data)`

**验收**:Postman 调 Dify API 能正确分类 5 类意图。

---

## 阶段 4:核心 Chat 路由(60 min)

> **这是 demo 的灵魂。**

`backend/routes/chat.py`:

```python
@router.post("/chat")
async def chat(req: ChatRequest):
    # 1. 限流
    # 2. 写/读 Redis 上下文
    # 3. 查 Redis 热点缓存 → 命中直接返回
    # 4. 调 Dify 分类意图
    # 5. 根据意图分支:
    #    consult → 调 Dify 知识库问答
    #    order → 查 PG → 调 Dify 生成
    #    member → 查 PG → 调 Dify 生成
    #    complain → 写工单 → 调 Dify 安抚
    #    chitchat → 调 Dify 闲聊
    # 6. 写 PG 会话日志(2 条:user + assistant)
    # 7. 写 Redis 热点缓存 + 更新上下文
    # 8. 返回
```

**关键细节**:
- 业务回路只发生在 4 类意图(order/member/complain/consult 中有 KB 没命中的);consult 大部分情况 Dify 一次就够
- 限流超过 20/min 返回 429 + 友好提示
- 每次响应里带 `intent` 和 `latency_ms`,前端显示出来当 demo 卖点

**验收**:5 类问题各能跑通,管理页能看到会话。

---

## 阶段 5:Feedback + 管理接口(60 min)

1. `POST /feedback` — 写 feedback 表
2. `GET /admin/feedback-aggregate?session_id=` — 聚合某会话各 conv 的反馈分布(useful/negative/total/avg)
3. `GET /admin/sessions?limit=20&range=&intent=&user=&q=` — 返回最近会话列表(JOIN 最后消息 + 反馈,可选筛选)
4. `GET /admin/session/{id}` — 会话详情(完整 messages + tickets + feedbacks)
5. `GET /admin/stats?range=&intent=&user=` — 返回:
   - `total_sessions`(按 session_id 去重)
   - `total_feedbacks`
   - `positive_rate` = (rating >= 4) / 总反馈
   - `intent_dist` = 各意图计数 dict
   - `today_sessions`(永远是今日绝对值,不受筛选影响)
6. `GET /admin/tickets?status=` — 工单列表 + `stats:{open,handling,closed,total}`
7. `POST /admin/tickets/{id}/status` — 改工单状态(open/handling/closed)
8. `GET /admin/hot-questions?limit=10` — 扫 Redis `cs:hot:*`,按 TTL 升序(快过期 = 最近问的)排前
9. `POST /admin/clear-context` — 清掉某用户 Redis `cs:ctx:{user_id}`
10. `POST /admin/seed` — TRUNCATE + 重新灌种

**关键细节**:
- feedback.rating 在 schema.sql 用 `BETWEEN 1 AND 5`(扩展自原来的 `IN (1,-1)`);启动时 `init_pool` 自动跑 schema.sql 做 `ALTER TABLE DROP CONSTRAINT IF EXISTS + ADD CONSTRAINT`,老数据 -1 用 `UPDATE … SET rating = 1` 先兼容
- get_recent_sessions 的 `$N` 占位符必须手动维护(`{n}$`:`args` 索引用 `len(args)+1`),不能用 `f"LIMIT {int(limit)}"` 否则会和别的 WHERE 子句拼成 `AND LIMIT` 语法错
- cards (附件) 字段会进 `set_hot` payload JSON,二次命中也能渲染

**验收**:`/admin/stats`、`/admin/sessions`、`/admin/tickets`、`/admin/hot-questions`、`/admin/clear-context` 全部 200,前端可看到筛选联动、抽屉详情、工单状态变更、热门榜。

---

## 阶段 6:Web 端(2 小时 → 实际半天)

`web/chat.html` + `web/admin.html` **整文件重写**(每个 1000+ 行,内联 CSS + JS),不再拆 `chat.js`/`admin.js`。FastAPI 用 `StaticFiles` 挂载 `/static` 备用。

### 6.1 `chat.html` 必备

| 模块 | 行为 |
|---|---|
| 头部 | 真连 `/admin/ping`(8 秒一次),绿点 + `PG · Redis ok`;杀 uvicorn 后由绿变红 |
| 副标题 | 实时统计 `👤 demo-user · 本会话 N 问 · 平均 Xms` |
| 快捷 chips | 6 个按 `data-tag="consult/order/member/complain/chitchat/cache"` 上色(紫/绿/橙/红/紫蓝/黄) |
| 输入区 | textarea 自适应撑高 · Enter 发 · Shift+Enter 换行(键盘提示) |
| 🗑 清空 | 二次确认 modal,真删 Redis `cs:ctx:{user_id}`,前端 reset sessionId + 重新发欢迎 |
| 气泡 | 渐变色块头像 · 顶部徽章组(badges 在 bubble 里、bubble-text 前) · 流式打字机(1 字 / 30ms + 闪烁光标) |
| 反馈行 | 5 档 emoji 按钮(😡 🤨 😐 🙂 🤩) · 💬 留言弹窗(黄色风格) · **累计点赞徽章**(🤩 N/M 觉得非常有帮助,绿/橙/红三档) · 📋 复制按钮 |
| 附件卡片 | 当 `data.cards` 有值时,在 bubble 末尾渲染 ≤ 3 张 link-card(渐变缩略图 + 标题 + 副标题 + 右上角 chip),点开新页 |
| Toast | 底部统一反馈(ok / err / 普通),2 秒自动消失 |
| Modal | 抽屉式 .modal-mask + .modal,点遮罩或取消关闭 |

### 6.2 `admin.html` 必备

| 模块 | 行为 |
|---|---|
| 顶部 | 6 元素:标题 + ping + 重置 + 主题切换(🌙/☀️,localStorage 记忆)+ 管理链接 |
| 筛选条 | 4 类:时间 pills(全部/今天/7d/30d)+ 意图多选 chips(5 色)+ 用户输入 + 关键词输入 → 联动 5 卡片 + 意图条 + 会话表 |
| 5 卡片 | 总会话 / 总反馈 / 好评率 / 今日会话 / 待处理工单 · 每张数字用渐变色,左侧 5px 渐变侧条带阴影,底部 sparkline 折线 + 末端白圆点 · 周环比 trend chip(↑ +X% / ↓ Y% / → 持平) |
| 左面板 | tab:意图分布 / 🔥 热门问题(扫 Redis) / 📋 工单状态(open/handling/closed 三档条形图) |
| 右面板 | tab:💬 会话(表格)/ 🎫 工单(可改状态 select) |
| 会话表 | 5 列:时间 / 最后消息(关键词高亮 `<mark>`)/ 意图徽章 / 耗时 / 缓存 · **每行可点击 → 抽屉** |
| 抽屉 | 右侧滑出(translateX) · 完整对话气泡流 + 关联工单卡片 + 反馈徽章 + 元信息 · Esc / 点遮罩关闭 |
| 暗色模式 | CSS Variables 一键切换,平滑过渡 |
| Loading | skeleton / flash 高亮数字 / 卡片数字变化时浅色闪一下 |

---

## 阶段 7:Demo 演示数据(15 min)

让 demo 第一次开箱就有东西看:

1. seed 完成后写一个 startup hook,自动调 `/chat` 5 次(覆盖 5 类意图),让 `/admin` 上来就有人气
2. README 写"5 个演示问题",用户复制粘贴即可
3. **新增**:README 列"评分示例 + 看图示例 + 复测缓存示例",让真演示场景更顺

**验收**:`docker compose down -v && docker compose up -d` 后,直接打开 `/admin` 就有人气;跑"有具体的实物图片嘛?" → 看到 3 张附件卡片。

## 阶段总览

| 阶段 | 时长 | 累计 | 关键产物 |
|---|---|---|---|
| 0. 骨架 | 15 min | 15 min | docker-compose 起得来 |
| 1. PG | 30 min | 45 min | 5 张表 + 种子 |
| 2. Redis | 20 min | 1h 5m | 客户端封装 |
| 3. Dify | ~~40 min~~ 跳过 | — | mock_llm 同形替代,demo 不依赖外部 LLM |
| 4. Chat 路由 | 60 min | 2h 45m | 5 类意图全跑通 |
| 5. 管理 | ~~20 min~~ 60 min | 3h 45m | 反馈+9 个 admin 接口 + schema 自动迁移 + cards 字段 |
| 6. Web | ~~30 min~~ 半天 | ~1 天 | 整文件 chat.html + admin.html,内联 CSS/JS,1400+ 行 |
| 7. 演示数据 | 15 min | ~1 天 | 自动种子 + 看图 demo |

**半天能跑通,完整交付 ~1 天。** 任何阶段卡住超过计划时间 2 倍,停下来切手动。

---

## 风险点 + 应对

| 风险 | 应对 |
|---|---|
| Dify 起不来(镜像/版本/端口冲突) | 阶段 0 先单独起 Dify,确认 OK 再接 backend;失败就降级为 mock Dify(返回固定意图) |
| LLM API Key 没配 | 阶段 3 用 Dify 自带的 `mock` 模型跑通,真 Key 后填 |
| Postgres 中文乱码 | 启动参数加 `LANG=C.UTF-8`,DDL 用 `TEXT` 而非 `VARCHAR` |
| Redis 容器化后端拿不到 | 走容器网络,不用 `localhost`;`.env` 里 `REDIS_URL=redis://redis:6379` |
| 限流误伤前端 | 限流 key 用 `user_id` 而非 IP,前端 demo 自填 |
| schema 升级老约束被拒 | 启动时先 `UPDATE feedback SET rating = 1 WHERE rating = -1`,再 DROP/ADD CONSTRAINT(见阶段 5 关键细节) |
| 异步 SQL 占位符错乱 | `$N` 必须手动维护(limit 用 `$N` 占位,不用 f-string 插值);`f"LIMIT {int(limit)}"` 会拼出 `AND LIMIT` 报错 |
| chrome 没 emoji 字体 | 📋 / ⚡ / 🎯 等 emoji 在裸 chrome 显示为占位符;代码层 OK,部署到带 emoji 字体的环境就正常 |
| cards 命中缓存丢 | set_hot 把 cards 一起写进 payload, get_hot 读出带回, chat.py 在 if hot/else 两个分支都要传 cards |

---

## Demo 时的演示路径(7 分钟完整版)

1. 打开 `/`,问"你们有什么风格的沙发?" → 演示 consult + 知识库
2. 问"我买的餐桌什么时候发货?" → 演示 order + PG 业务回路
3. 问"我是金卡会员有什么权益?" → 演示 member
4. 问"我买的柜子有划痕怎么办?" → 演示 complain + 自动开工单
5. 切到 `/admin/tickets` tab,看到工单状态是 open → 改成 handling → toast 确认
6. 再问一次沙发 → 演示 Redis 热点缓存(响应 < 50ms,徽章 ⚡ 缓存命中)
7. **问"有具体的实物图片嘛?"** → **演示 3 张附件卡片**(门店实景 / 产品手册 / 工艺视频)
8. 切到 `/admin`,看会话列表 → **点任一行**抽屉滑出,看完整对话流 + 关联工单卡片
9. 看 5 卡片底部 sparkline + trend chip(↑/↓/→)
10. 切 🌙 暗色模式 → 整页平滑变色

**这 10 步覆盖所有技术点 + 视觉/交互特性,7 分钟讲完。**
