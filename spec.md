# 家具门店智能客服 Demo — Spec

> 目标:用一个**独立、可一键启动**的 demo,展示「Postgres + Redis + Dify + Python」在智能客服场景下的协作方式。
> 业务场景:家具门店(沙发/床/餐桌/定制柜等)的在线客服。

---

## 1. 业务场景

家具门店客服接待来自 Web 端的用户咨询,用户可能问:

1. **业务咨询** — "你们有什么风格的沙发?"、"实木床有哪些材质?"、"定制柜怎么收费?"
2. **订单查询** — "我上个月定的沙发什么时候发货?"、"我的订单到哪了?"、"我还能改尺寸吗?"
3. **会员服务** — "我是金卡会员有什么权益?"、"我的积分能换什么?"、"怎么升级银卡?"
4. **售后投诉** — "我买的餐桌有划痕怎么办?"、"送货师傅态度不好"、"想退换货"
5. **闲聊兜底** — "你好"、"在吗"、"谢谢" 等

每类意图走不同处理路径,见 §3。

---

## 2. 系统组成

| 组件 | 角色 | Demo 中的具体职责 |
|---|---|---|
| **Python (FastAPI)** | 编排层 | 暴露 HTTP API;读写 Postgres/Redis;转发到 Dify;收集反馈 |
| **PostgreSQL 15** | 业务数据 | 存会员/订单/会话日志/反馈 |
| **Redis 7** | 会话粘合剂 | 短期会话上下文(最近 5 轮)、限流、热点问题缓存 |
| **Dify 1.x** | 大脑 | 意图分类 + RAG 知识问答 + 最终回答生成(全部在一个 Chatflow 工作流里) |
| **HTML/JS** | 聊天 UI | 一个静态页,fetch 后端 API,显示对话气泡和反馈按钮 |

**关键设计:Python 跑业务回路,Dify 跑对话大脑。**
- Dify 不直接连业务库。它只做"理解用户 + 读 FAQ + 生成回答"。
- 当用户问"我定的沙发到哪了",Dify 识别出意图 = 订单查询,把意图返回给 Python。
- Python 查 Postgres 拿到真实订单,再调一次 Dify(把订单数据塞进上下文),让 Dify 生成最终回答。
- 这样改业务库结构时,只需要改 Python,**不用改 Dify 工作流**。

---

## 3. 5 类意图的处理路径

```
用户消息
  │
  ▼
[POST /chat] → Python
  │
  ├─ 写 Redis: 记录用户最近 5 轮对话(摘要)
  ├─ 限流检查: 同一用户 1 分钟内最多 20 次
  ├─ 热点缓存检查: 同样的问题 10 分钟内问过,直接返回缓存答案
  │
  ▼
[第一次调 Dify] — 意图分类
  │  payload: { user_message, recent_context }
  │  Dify 工作流第一节点: LLM 分类 → 返回 intent ∈ {consult / order / member / complain / chitchat}
  │
  ▼
Python 根据 intent 分支:
  │
  ├─ consult    → 调 Dify 知识库问答 → 直接返回
  ├─ order      → SELECT 订单 → 把结果塞进 prompt → 调 Dify 生成回答
  ├─ member     → SELECT 会员 → 同上
  ├─ complain   → INSERT 工单 → 调 Dify 生成安抚话术
  └─ chitchat   → 调 Dify 闲聊节点(固定 prompt) → 返回
  │
  ▼
[第二次调 Dify] — 生成最终回答(可能不需要,看分支)
  │
  ▼
Python 写 Postgres(会话日志) + 写 Redis(更新上下文+热点缓存) → 返回前端
```

---

## 4. 数据模型(最小集)

### 4.1 Postgres 表

```sql
-- 会员(用于 member 意图查询)
members (
  id            uuid PK,
  phone         text UNIQUE NOT NULL,
  name          text NOT NULL,
  level         text NOT NULL,         -- 普通 / 银卡 / 金卡 / 钻石
  points        int  DEFAULT 0,
  created_at    timestamptz DEFAULT now()
)

-- 订单(用于 order 意图查询)
orders (
  id            uuid PK,
  member_id     uuid REFERENCES members(id),
  product_name  text NOT NULL,         -- 北欧风三人沙发 / 实木餐桌 …
  category      text NOT NULL,         -- 沙发 / 床 / 餐桌 / 柜子
  status        text NOT NULL,         -- 已下单 / 生产中 / 已发货 / 配送中 / 已签收 / 已取消
  ordered_at    timestamptz,
  shipped_at    timestamptz,
  delivered_at  timestamptz,
  amount        numeric(10,2),
  notes         text
)

-- 会话日志
conversations (
  id            uuid PK,
  session_id    text NOT NULL,         -- 前端生成的 UUID,贯穿整次会话
  user_id       text NOT NULL,         -- demo 中用 "demo-user" 或手机号
  role          text NOT NULL,         -- user / assistant
  content       text NOT NULL,
  intent        text,                  -- 仅 assistant 行填
  latency_ms    int,                   -- 仅 assistant 行填
  cached        boolean DEFAULT false, -- 是否走了 Redis 热点缓存
  created_at    timestamptz DEFAULT now()
)

-- 反馈(👍/👎/等)
feedback (
  id            uuid PK,
  conversation_id uuid REFERENCES conversations(id),
  rating        int NOT NULL CHECK (rating BETWEEN 1 AND 5),
  comment       text,
  created_at    timestamptz DEFAULT now()
)

-- 工单(complain 意图自动开)
tickets (
  id            uuid PK,
  session_id    text NOT NULL,
  member_id     uuid REFERENCES members(id),
  category      text NOT NULL,         -- 质量问题 / 物流问题 / 服务态度 / 退换货 / 建议
  description   text NOT NULL,
  status        text DEFAULT 'open',   -- open / handling / closed
  created_at    timestamptz DEFAULT now()
)
```

种子数据:`members` 3 条(覆盖 4 个等级)、`orders` 8 条(覆盖不同状态/品类,便于演示)。

### 4.2 Redis Key 设计

| Key 模式 | 类型 | 用途 | TTL |
|---|---|---|---|
| `cs:ctx:{user_id}` | string (JSON) | 最近 5 轮对话摘要 | 30 分钟 |
| `cs:rl:{user_id}` | string (int) | 限流计数 | 60 秒 |
| `cs:hot:{question_hash}` | string (JSON) | 热点问题答案 + 可选附件卡片缓存(命中后跳过 Dify + 卡片缓存) | 10 分钟 |

> **演进:** demo 阶段把热点问题原问题文本 + 答案 + 意图 + 可选附件卡片都打包进 JSON。
> 后台热门榜可展示原问题,前端命中缓存也能保留卡片。

---

## 5. Dify 工作流设计(Chatflow,1 个)

工作流名:`furniture_cs_main`

### 节点序列

1. **开始** — 输入: `user_message` (string), `recent_context` (string,JSON)
2. **意图分类**(LLM 节点) — prompt 列出 5 个意图 + 各自 few-shot,输出 `intent` 和 `confidence`
3. **条件分支**(IF/ELSE 节点) — 按 `intent` 路由:
   - consult → 节点 4
   - order → 节点 5
   - member → 节点 6
   - complain → 节点 7
   - chitchat → 节点 8
4. **知识库问答** — Dify 内置 Knowledge Retrieval,从 `furniture_faq` 知识库检索 Top 3 → LLM 综合回答
5. **订单问答占位** — Python 在调用前已经把订单塞进 `order_context` 变量,这里只做"基于以下订单信息回答用户问题"的 LLM 调用
6. **会员问答占位** — 同上,基于 `member_context`
7. **投诉安抚** — 固定 prompt 模板 + LLM 生成
8. **闲聊** — 固定 prompt 模板 + LLM 生成
9. **结束** — 输出 `answer` (string), `intent` (string)

### 知识库 `furniture_faq`

10 篇 Markdown 文本,放在 `dify/knowledge/faq/` 目录,启动时通过 Dify API 导入:
- 品牌/门店介绍类 3 篇
- 品类/材质/价格类 3 篇
- 保养/使用注意事项类 2 篇
- 售后政策(退换/保修/物流)类 2 篇

---

## 6. HTTP API

> 所有返回 JSON;`/admin/*` 不要求鉴权(demo 阶段)。
> 错误统一返回 `{"detail": "..."}`,状态码 400/404/422。

### 6.1 主入口

| Method | Path | 用途 | 入参 | 出参 |
|---|---|---|---|---|
| POST | `/chat` | 主入口 | `{user_id, message, session_id?}` | `{answer, intent, latency_ms, cached, session_id, conversation_id, badges:[…], cards?:[…]}` |

`/chat` 关键字段:
- `badges` — 展示用徽章:`🎯 consult` / `⚡ 热点缓存` / `🎫 已开工单` / `⚡ 快速`
- `cards` — 附件链接卡片(可选);当用户触发"想看图/样图/图册/有图"等关键词时返回 3 张产品图册/视频/微信导购卡片。命中缓存时 cards 也带回(已写入 Redis payload)

### 6.2 反馈

| Method | Path | 用途 | 入参 | 出参 |
|---|---|---|---|---|
| POST | `/feedback` | 反馈 | `{conversation_id, rating:1..5, comment?}` | `{ok:true, feedback_id, rating}` |
| GET  | `/admin/feedback-aggregate?session_id=` | 聚合某会话各 conv 的反馈分布 | `session_id`(可选) | `{<conv_id>: {useful, negative, total, avg}}` |

`rating` 语义:**1=很差 2=较差 3=还可以 4=挺有用 5=非常棒**(原来只支持 👍=1 / 👎=-1,扩展为 5 档 emoji)

### 6.3 管理接口

| Method | Path | 用途 | 入参 | 出参 |
|---|---|---|---|---|
| GET | `/admin/ping` | 健康检查 | — | `{pg, redis}` |
| GET | `/admin/stats` | 统计 + 4 卡片 | `range=all|today|7d|30d, intent=…, user=…` | `{total_sessions, total_feedbacks, positive_rate, intent_dist, today_sessions}` |
| GET | `/admin/sessions` | 会话列表 | `limit, range, intent, user, q` | `[{session_id, last_at, msg_count, last_user_message, last_intent, last_latency_ms, last_answer}, …]` |
| GET | `/admin/session/{id}` | 会话详情 | — | `{session_id, user_id, started_at, last_at, msg_count, messages:[…], tickets:[…], feedbacks:[…]}` |
| GET | `/admin/tickets?status=` | 工单列表 | `status=all\|open\|handling\|closed` | `{items:[…], stats:{open,handling,closed,total}}` |
| POST | `/admin/tickets/{id}/status` | 改工单状态 | `{status:open\|handling\|closed}` | `{ok:true}` |
| GET | `/admin/hot-questions?limit=10` | 扫 Redis 热点 | `limit`(默认 10) | `[{question, answer_preview, intent, ttl_seconds, …}, …]` |
| POST | `/admin/clear-context` | 清空某用户 Redis 上下文 | `{user_id}` | `{ok:true, deleted:bool}` |
| POST | `/admin/seed` | 清表 + 灌种 | — | `{ok:true, seeded:{members, orders}}` |
| GET | `/admin` | 管理页 | — | HTML(`web/admin.html`) |
| GET | `/` | 聊天页 | — | HTML(`web/chat.html`) |

### 6.4 前端页面能力

| 页面 | 主要功能 |
|---|---|
| `/` `chat.html` | 头部真连后端 ping(杀进程立刻变红) · 6 个按意图上色的快捷 chips(咨询紫/订单绿/会员橙/投诉红/闲聊紫蓝/缓存黄) · 流式打字机(1 字 / ~30 ms) · 消息顶部徽章组 · **5 档 emoji 评分** + 💬 留言弹窗 + **累计点赞徽章**(🤩 1/1 觉得非常有帮助,绿/橙/红三档) + 📋 复制按钮 · 🗑 清空对话二次确认 modal · 输入框 Enter 发 / Shift+Enter 换行 |
| `/admin` `admin.html` | 5 卡片全部带 sparkline 折线 + 周环比 ↑↓ trend chip · 时间/意图多选/用户/关键词 4 类筛选条联动 · 左面板 意图/🔥 热门问题(扫 Redis)/工单状态 3 tab · 右面板 会话/工单 2 tab · **点会话行抽屉**(完整对话气泡 + 关联工单 + 元信息) · 工单状态可改 · 暗色/亮色主题 + localStorage 记忆 |

---

## 7. 项目结构

```
cs-demo/
├── spec.md              ← 本文件
├── plan.md              ← 实施计划
├── tasks.md             ← 任务拆解
├── docker-compose.yml   # pg + redis + dify + backend 一键起
├── .env.example         # 环境变量样例
├── README.md            ← 启动命令 + 演示问题
├── backend/
│   ├── app.py           # FastAPI 主入口(启动时自动跑 schema.sql)
│   ├── db.py            # Postgres 连接池 + 业务查询
│   ├── redis_client.py  # Redis 客户端(5 + list_hot_questions 方法)
│   ├── mock_llm.py      # 关键词分类 + 模板回答(替代 Dify,接口同形)
│   ├── seed.py          # 灌种子数据
│   ├── requirements.txt
│   ├── schema.sql       # 5 张表 DDL + 启动时自动 ALTER 迁移
│   └── routes/
│       ├── chat.py      # POST /chat + 流式 + 卡片
│       ├── feedback.py  # POST /feedback + GET aggregate
│       └── admin.py     # 管理 + 工单 + 热门 + clear-context
├── dify/
│   ├── knowledge/faq/*.md           ← 知识库源文件
│   └── import_kb.py                 ← 通过 Dify API 导入知识库
└── web/
    ├── chat.html        ← 聊天页(整文件内联 CSS/JS)
    └── admin.html       ← 管理页(整文件内联 CSS/JS)
```

**注:** `mock_llm.py` 现在同形替代 `dify_client.py`(阶段 3 跳过);Dify 真接时把 `mock_llm` import 替换为 `dify_client.generate_answer` 即可,接口契约不变。

---

## 8. 验收标准

- [x] `docker compose up` 一键启动,5 分钟内能访问 `http://localhost:8000/` 看到聊天页
- [x] 5 类意图各能跑通一个示例问题(参考 `tasks.md` 验收用例)
- [x] 第二次问同一个问题,响应时间明显缩短(命中 Redis 热点缓存)
- [x] Postgres 里有真实的会话日志和反馈数据
- [x] 管理页能看到会话列表和意图分布
- [x] `README.md` 给出 5 行启动命令
- [x] 头部状态真连后端,杀 uvicorn 后状态由绿变红,进程起来后自动恢复绿
- [x] 反馈扩展为 5 档 emoji,后端 schema 自动迁移到 `rating BETWEEN 1 AND 5`
- [x] 点会话行抽屉展示完整对话 + 关联工单 + 元信息
- [x] 工单面板可看列表 + 状态可改(`/admin/tickets/{id}/status`)
- [x] "想看图" 类请求会返回 3 张附件卡片,2 次同问缓存命中同时带回卡片
- [x] admin 5 卡片全部带 sparkline + 周环比 trend
- [x] 暗色主题 + localStorage 记忆

---

## 9. 非目标(明确不做)

- ❌ 不接入真实 LLM API Key 的多供应商切换 — demo 用环境变量配一个就行
- ❌ 不做用户登录鉴权 — `user_id` 由前端随便填
- ❌ 不做 Dify 高可用/集群部署 — 单实例跑通即可
- ❌ 不做移动端适配 — Web 端即可
- ❌ 不接真实图库 — "想看图" 返回静态示例卡片(产品手册/视频/微信导购),demo 阶段不做 CDN/OSS 接入
