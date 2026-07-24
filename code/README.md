# 家具门店智能客服 Demo

> 一个独立可一键启动的 demo,展示 Postgres + Redis + Dify + Python 在智能客服场景下的协作。
> 业务场景:家具门店(沙发/床/餐桌/定制柜等)在线客服。
> 设计文档见同目录的 `spec.md` / `plan.md` / `tasks.md`。

---

## 5 行启动命令

```bash
cd /Users/scottclaw/Desktop/code/家具门店智能客服/code
cp .env.example .env                    # 第一次需要
docker compose up -d --build            # 起 pg + redis + dify + backend
docker compose logs -f backend          # 看后端启动日志
curl http://localhost:8000/             # 应返回 {"status":"ok",...}
```

打开浏览器:
- 后端根路径:http://localhost:8000/
- Dify Web UI:http://localhost:3000/(阶段 3 才需要)
- 聊天 UI:http://localhost:8000/(阶段 6 才完整)
- 管理 UI:http://localhost:8000/admin(阶段 6 才完整)

---

## 端口分配

| 服务 | 容器端口 | 宿主机端口 | 说明 |
|---|---|---|---|
| backend | 8000 | **8000** | FastAPI |
| postgres | 5432 | **5433** | 不与本地 PG 冲突 |
| redis | 6379 | **6380** | 不与本地 Redis 冲突 |
| dify-api | 5001 | **5001** | Dify 后端 |
| dify-web | 3000 | **3000** | Dify Web UI |

> **本地实测配置**(`code/.env`):直接连本机 PG(`5432`)和 Redis(`6379`),不走容器端口 — 见 `code/.env.example` 默认值。

---

## 当前进度

- [x] **阶段 0:骨架** — docker-compose 起得来,`GET /` 返回 ok
- [x] **阶段 1:Postgres 数据层** — 5 张表 + 种子
- [x] **阶段 2:Redis 客户端** — 5 个核心方法 + `list_hot_questions`
- [x] **阶段 3:Dify 工作流** — 跳过(用 `mock_llm.py` 同形替代,后续可改 import 切到 `dify_client`)
- [x] **阶段 4:核心 Chat 路由** — 5 类意图全跑通;流式;附件卡片
- [x] **阶段 5:Feedback + 管理接口** — 9 个 admin 接口 + feedback-aggregate + schema 自动迁移
- [x] **阶段 6:Web 端** — `chat.html` + `admin.html` 整文件重写,内联 CSS+JS
- [x] **阶段 7:演示数据** — 可选 startup hook;演示清单见下方

**完成度**:7/7(阶段 3 跳过视为已交付)

---

## 目录结构

```
code/
├── docker-compose.yml       # 一键起全部服务
├── .env.example             # 环境变量样例
├── README.md                # 本文件
├── backend/                 # FastAPI
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app.py               # 入口(启动时自动跑 schema.sql 迁移)
│   ├── db.py                # 阶段 1 + 业务查询
│   ├── redis_client.py      # 阶段 2 + list_hot_questions
│   ├── mock_llm.py          # 阶段 3 替代:同形 generate_answer(可选 cards)
│   ├── seed.py              # 阶段 1
│   ├── schema.sql           # 阶段 1 + feedback.rating 1..5 自动迁移
│   └── routes/
│       ├── chat.py          # POST /chat + cards 字段
│       ├── feedback.py      # POST /feedback + GET /admin/feedback-aggregate
│       └── admin.py         # 9 个 admin 接口
├── dify/
│   ├── knowledge/faq/       # 阶段 3 - 10 篇 FAQ
│   ├── import_kb.py         # 阶段 3
│   └── workflow_dsl.yml     # 阶段 3(可选)
└── web/
    ├── chat.html            # 整文件内联 CSS/JS - 流式 + 5 档 emoji + 附件卡片
    └── admin.html           # 整文件内联 CSS/JS - 5 卡片 + 抽屉 + 工单
```

---

## 常用命令

```bash
# 停服 + 清数据(慎用,会清空 PG/Redis 全部数据)
docker compose down -v

# 只重启某个服务
docker compose restart backend

# 进 PG 容器看数据
docker exec -it cs_demo_pg psql -U demo -d cs_demo

# 进 Redis 容器
docker exec -it cs_demo_redis redis-cli

# 看后端实时日志
docker compose logs -f backend

# ===== 本地直跑(本机 PG/Redis,不走容器)=====
cd code/backend
python3 -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload
# 启动时会自动跑 schema.sql,含 feedback.rating 1..5 ALTER 迁移
# 修改 mock_llm 关键词后无需重启浏览器 — 但要重启 uvicorn 才生效
```

## 反馈 rating 字段说明

`feedback.rating` 范围:`1..5`(原 demo 是 `1 / -1`,已升级为 5 档):
- 1 = 很差 😡
- 2 = 较差 🤨
- 3 = 还可以 😐
- 4 = 挺有用 🙂
- 5 = 非常棒 🤩

> **data 迁移:** 启动时 `init_pool` 自动跑 `UPDATE feedback SET rating = 1 WHERE rating = -1` → `DROP CONSTRAINT → ADD CONSTRAINT`。
> 老的 `IN(1,-1)` 会被升级到 `BETWEEN 1 AND 5`,老数据 -1 自动映射为 1(近似正面)。

---

## 演示问题清单(阶段 7 完整版)

```bash
# ===== 聊天页(/)=====

# 5 类意图 + 复测缓存 + 看图(7 条主线)
1. 你们有什么风格的沙发?                # consult
2. 我买的餐桌什么时候发货?               # order
3. 我是金卡会员有什么权益?              # member
4. 我买的柜子有划痕怎么办                # complain → 自动开工单
5. 你好                                 # chitchat
6. 再问一次沙发                         # 命中热点缓存(⚡ < 50ms)
7. 有具体的实物图片嘛?                    # 看图:3 张附件卡片(门店实景/产品手册/工艺视频)

# 评分演示:点客服气泡底部 5 个 emoji,看累计徽章 + 点 💬 留言 + 点 📋 复制

# ===== 管理页(/admin)=====

# 切换 🌙 暗色模式
# 时间 pills 切;意图 chips 多选;输关键词(沙发)看黄色高亮
# 点会话行 → 抽屉滑出看完整对话 + 工单卡片
# 切 🎫 工单 tab → 改状态 select → toast
# 切 🔥 热门问题 → 看金银铜牌 + 倒计时
# 切 📋 工单状态 → 看三档比例
```

> 完整 7-10 步演示脚本(7 分钟讲完)见 `../plan.md` "Demo 时的演示路径"。
