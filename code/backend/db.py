"""Postgres 连接池 + 一些查询方法"""
from __future__ import annotations

from pathlib import Path

import asyncpg
import config

_pool: asyncpg.Pool | None = None


async def init_pool() -> asyncpg.Pool:
    """启动时调一次 - 创建连接池 + 执行 schema.sql"""
    global _pool
    if _pool is not None:
        return _pool
    _pool = await asyncpg.create_pool(
        dsn=config.DATABASE_URL,
        min_size=1,
        max_size=10,
        command_timeout=10,
    )
    # 执行 schema.sql 自动迁移(CREATE TABLE IF NOT EXISTS 是幂等的)
    schema_path = Path(__file__).parent / "schema.sql"
    if schema_path.exists():
        raw = schema_path.read_text(encoding="utf-8")
        # 先逐行剥离以 -- 开头的整行注释,再按 ; 切
        lines = [ln for ln in raw.split("\n") if not ln.strip().startswith("--")]
        no_comments = "\n".join(lines)
        statements = [s.strip() for s in no_comments.split(";") if s.strip()]
        async with _pool.acquire() as conn:
            for stmt in statements:
                head = stmt.split("\n", 1)[0].strip()
                try:
                    await conn.execute(stmt)
                except Exception as e:
                    # ALTER TABLE 在 PG 里偶发幂等性问题,记一下别让启动崩
                    print(f"[schema] skip {head[:60]}... : {type(e).__name__}: {str(e)[:80]}")
    return _pool


# _POSIX_CTI: extra safe schema executor for ALTER statements with IF NOT EXISTS clauses
def _normalize_sql(sql: str) -> list[str]:
    """切成可独立 exec 的语句;剥离 -- 注释行"""
    cleaned = []
    for line in sql.split("\n"):
        if line.strip().startswith("--"):
            continue
        cleaned.append(line)
    return [s.strip() for s in "\n".join(cleaned).split(";") if s.strip()]  # type: ignore[return-value]


async def close_pool():
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("DB pool not initialized; call init_pool() first")
    return _pool


async def ping() -> bool:
    """健康检查"""
    pool = get_pool()
    async with pool.acquire() as conn:
        v = await conn.fetchval("SELECT 1")
        return v == 1


# ---- 业务查询 ----

async def get_member_by_phone(phone: str) -> dict | None:
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, phone, name, level, points FROM members WHERE phone = $1",
            phone,
        )
        return dict(row) if row else None


async def get_orders_by_member(member_id: str) -> list[dict]:
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, product_name, category, status, ordered_at,
                      shipped_at, delivered_at, amount, notes
               FROM orders
               WHERE member_id = $1
               ORDER BY ordered_at DESC""",
            member_id,
        )
        return [dict(r) for r in rows]


async def get_recent_orders_for_demo_user(limit: int = 5) -> list[dict]:
    """Demo 场景:user_id 是 'demo-user' 时,取最新 5 个订单"""
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT o.id, o.product_name, o.category, o.status,
                      o.ordered_at, o.shipped_at, o.delivered_at,
                      o.amount, o.notes, m.name AS member_name, m.level
               FROM orders o
               JOIN members m ON m.id = o.member_id
               ORDER BY o.ordered_at DESC
               LIMIT $1""",
            limit,
        )
        return [dict(r) for r in rows]


async def insert_conversation(
    session_id: str,
    user_id: str,
    role: str,
    content: str,
    intent: str | None = None,
    latency_ms: int | None = None,
    cached: bool = False,
) -> str:
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO conversations
               (session_id, user_id, role, content, intent, latency_ms, cached)
               VALUES ($1, $2, $3, $4, $5, $6, $7)
               RETURNING id""",
            session_id, user_id, role, content, intent, latency_ms, cached,
        )
        return str(row["id"])


async def insert_feedback(conversation_id: str, rating: int, comment: str | None) -> str:
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO feedback (conversation_id, rating, comment)
               VALUES ($1, $2, $3)
               RETURNING id""",
            conversation_id, rating, comment,
        )
        return str(row["id"])


async def insert_ticket(
    session_id: str,
    member_id: str | None,
    category: str,
    description: str,
) -> str:
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO tickets (session_id, member_id, category, description)
               VALUES ($1, $2, $3, $4)
               RETURNING id""",
            session_id, member_id, category, description,
        )
        return str(row["id"])


# ---- 统计 ----

# ---- 后台接口 ----

def _range_clause(range_key: str) -> tuple[str, list]:
    """把时间范围转成 SQL 片段,返回 (where 片段, 参数列表)"""
    if range_key == "today":
        return "c.created_at >= CURRENT_DATE", []
    if range_key == "7d":
        return "c.created_at >= now() - interval '7 days'", []
    if range_key == "30d":
        return "c.created_at >= now() - interval '30 days'", []
    return "", []  # all


def _intent_filter_clause(intents: list[str]) -> tuple[str, list]:
    """多选意图 → SQL"""
    if not intents:
        return "", []
    placeholders = ",".join(f"${i+1}" for i in range(len(intents)))
    return f"AND c.intent IN ({placeholders})", intents


def _keyword_clause(q: str) -> tuple[str, list]:
    """关键词搜索 user+assistant 双方 content"""
    if not q:
        return "", []
    return "AND (c.content ILIKE $1)", [f"%{q}%"]


async def get_stats(
    range_key: str = "all",
    intents: list[str] | None = None,
    user_id: str | None = None,
) -> dict:
    """统计,支持时间和意图筛选"""
    pool = get_pool()
    intents = intents or []
    range_sql, range_args = _range_clause(range_key)
    intent_sql, intent_args = _intent_filter_clause(intents)
    user_sql = ""
    user_args: list = []
    if user_id:
        # 用户筛选需要拼到同一个 WHERE 里,简单点直接用 c.user_id
        param_idx = len(range_args) + len(intent_args) + 1
        user_sql = f"AND c.user_id = ${param_idx}"
        user_args = [user_id]

    where_user = f"WHERE role = 'user'"
    where_ai = f"WHERE role = 'assistant' AND intent IS NOT NULL"
    # 拼到子句
    extra = " AND ".join(filter(None, [
        range_sql.replace("c.", ""),  # 在子句里不写 c.
        user_sql.replace("c.", ""),
    ]))
    if extra:
        where_user += " AND " + extra
        where_ai += " AND " + extra
    # intent 筛选只用 AI 那一侧
    if intent_sql:
        where_ai += " " + intent_sql

    # 参数顺序: extra(?, user?) 然后 intent_args
    # 因为 extra 里的 placeholders 从 1 开始,后续追加
    sql_args = range_args + user_args + intent_args

    async with pool.acquire() as conn:
        # 用一个动态拼接执行(简单安全:list comprehension 控制参数)
        total_sessions = await conn.fetchval(
            f"SELECT count(DISTINCT session_id) FROM conversations c "
            f"WHERE 1=1 "
            + (f"AND {range_sql} " if range_sql else "")
            + (f"{user_sql} " if user_sql else ""),
            *(range_args + user_args),
        )
        total_feedbacks = await conn.fetchval(
            f"SELECT count(*) FROM feedback f "
            f"WHERE EXISTS (SELECT 1 FROM conversations c WHERE c.id = f.conversation_id "
            f"{('AND ' + range_sql) if range_sql else ''} "
            f"{user_sql + ' ' if user_sql else ''}"
            f")",
            *(range_args + user_args),
        )
        positive = await conn.fetchval(
            f"SELECT count(*) FROM feedback f "
            f"WHERE f.rating >= 4 AND EXISTS (SELECT 1 FROM conversations c WHERE c.id = f.conversation_id "
            f"{('AND ' + range_sql) if range_sql else ''} "
            f"{user_sql + ' ' if user_sql else ''}"
            f")",
            *(range_args + user_args),
        )
        positive_rate = round(positive / total_feedbacks * 100, 1) if total_feedbacks else 0.0

        intent_query = (
            "SELECT c.intent, count(*) AS cnt FROM conversations c "
            f"WHERE c.role = 'assistant' AND c.intent IS NOT NULL "
            + (f"AND {range_sql} " if range_sql else "")
            + (f"{user_sql} " if user_sql else "")
            + (f"{intent_sql} " if intent_sql else "")
            + "GROUP BY c.intent ORDER BY cnt DESC"
        )
        rows = await conn.fetch(intent_query, *sql_args)
        intent_dist = {r["intent"]: r["cnt"] for r in rows}

        # 今日会话数(不受筛选影响 - 永远显示今天绝对值)
        today_sessions = await conn.fetchval(
            "SELECT count(DISTINCT session_id) FROM conversations "
            "WHERE created_at >= CURRENT_DATE"
        )

        return {
            "total_sessions": total_sessions or 0,
            "total_feedbacks": total_feedbacks or 0,
            "positive_rate": positive_rate,
            "intent_dist": intent_dist,
            "today_sessions": today_sessions or 0,
        }


async def get_recent_sessions(
    limit: int = 20,
    range_key: str = "all",
    intents: list[str] | None = None,
    user_id: str | None = None,
    keyword: str | None = None,
) -> list[dict]:
    """最近会话列表,支持筛选"""
    pool = get_pool()
    intents = intents or []
    range_sql, range_args = _range_clause(range_key)

    # 手动维护 $N 占位符 + where 片段
    wheres = ["c.role = 'user'"]
    args: list = []
    if keyword:
        args.append(f"%{keyword}%")
        wheres.append(f"c.content ILIKE ${len(args)}")
    if range_sql:
        # range_sql 形如 "c.created_at >= CURRENT_DATE" — 不需要参数
        wheres.append(range_sql)
        args += range_args
    if user_id:
        args.append(user_id)
        wheres.append(f"c.user_id = ${len(args)}")
    limit_n = len(args) + 1
    where_sql = " AND ".join(wheres)

    async with pool.acquire() as conn:
        # 先取出 session 级聚合,只算 user 行(确保每 session 只列一次)
        sql = f"""SELECT c.session_id, max(c.created_at) AS last_at, count(*) AS msg_count
               FROM conversations c
               WHERE {where_sql}
               GROUP BY c.session_id
               ORDER BY last_at DESC
               LIMIT ${limit_n}"""
        rows = await conn.fetch(sql, *args, int(limit))

        result = []
        for r in rows:
            sid = r["session_id"]
            last_user = await conn.fetchrow(
                """SELECT content FROM conversations
                   WHERE session_id = $1 AND role = 'user'
                   ORDER BY created_at DESC LIMIT 1""",
                sid,
            )
            last_ai = await conn.fetchrow(
                """SELECT content, intent, latency_ms FROM conversations
                   WHERE session_id = $1 AND role = 'assistant'
                   ORDER BY created_at DESC LIMIT 1""",
                sid,
            )
            last_intent = last_ai["intent"] if last_ai else None
            if intents and last_intent not in intents:
                continue
            if keyword:
                last_user_content = last_user["content"] if last_user else ""
                if keyword.lower() not in last_user_content.lower():
                    continue

            result.append({
                "session_id": sid,
                "last_at": r["last_at"].isoformat(),
                "msg_count": r["msg_count"],
                "last_user_message": last_user["content"] if last_user else None,
                "last_intent": last_intent,
                "last_latency_ms": last_ai["latency_ms"] if last_ai else None,
                "last_answer": last_ai["content"] if last_ai else None,
            })
        return result


async def get_session_detail(session_id: str) -> dict | None:
    """返回某个 session 完整对话流 + 该 session 关联的工单"""
    pool = get_pool()
    async with pool.acquire() as conn:
        msgs = await conn.fetch(
            """SELECT id, user_id, role, content, intent, latency_ms, cached, created_at
               FROM conversations
               WHERE session_id = $1
               ORDER BY created_at ASC""",
            session_id,
        )
        if not msgs:
            return None
        tickets = await conn.fetch(
            """SELECT id, category, description, status, created_at
               FROM tickets WHERE session_id = $1 ORDER BY created_at ASC""",
            session_id,
        )
        feedbacks = await conn.fetch(
            """SELECT f.id, f.rating, f.comment, f.created_at, c.role
               FROM feedback f
               JOIN conversations c ON c.id = f.conversation_id
               WHERE c.session_id = $1
               ORDER BY f.created_at ASC""",
            session_id,
        )
        return {
            "session_id": session_id,
            "user_id": msgs[0]["user_id"] if "user_id" in msgs[0] else None,
            "started_at": msgs[0]["created_at"].isoformat(),
            "last_at": msgs[-1]["created_at"].isoformat(),
            "msg_count": len(msgs),
            "messages": [
                {
                    "id": str(m["id"]),
                    "role": m["role"],
                    "content": m["content"],
                    "intent": m["intent"],
                    "latency_ms": m["latency_ms"],
                    "cached": m["cached"],
                    "created_at": m["created_at"].isoformat(),
                }
                for m in msgs
            ],
            "tickets": [
                {
                    "id": str(t["id"]),
                    "category": t["category"],
                    "description": t["description"],
                    "status": t["status"],
                    "created_at": t["created_at"].isoformat(),
                }
                for t in tickets
            ],
            "feedbacks": [
                {
                    "id": str(f["id"]),
                    "rating": f["rating"],
                    "comment": f["comment"],
                    "created_at": f["created_at"].isoformat(),
                }
                for f in feedbacks
            ],
        }


async def list_tickets(status: str | None = None) -> list[dict]:
    pool = get_pool()
    async with pool.acquire() as conn:
        if status and status != "all":
            rows = await conn.fetch(
                """SELECT t.id, t.session_id, t.category, t.description, t.status,
                          t.created_at,
                          c.last_user_msg,
                          m.name AS member_name, m.phone AS member_phone
                   FROM tickets t
                   LEFT JOIN LATERAL (
                       SELECT content AS last_user_msg FROM conversations
                       WHERE session_id = t.session_id AND role = 'user'
                       ORDER BY created_at DESC LIMIT 1
                   ) c ON true
                   LEFT JOIN members m ON m.id = t.member_id
                   WHERE t.status = $1
                   ORDER BY t.created_at DESC""",
                status,
            )
        else:
            rows = await conn.fetch(
                """SELECT t.id, t.session_id, t.category, t.description, t.status,
                          t.created_at,
                          c.last_user_msg,
                          m.name AS member_name, m.phone AS member_phone
                   FROM tickets t
                   LEFT JOIN LATERAL (
                       SELECT content AS last_user_msg FROM conversations
                       WHERE session_id = t.session_id AND role = 'user'
                       ORDER BY created_at DESC LIMIT 1
                   ) c ON true
                   LEFT JOIN members m ON m.id = t.member_id
                   ORDER BY t.created_at DESC""",
            )
        return [
            {
                "id": str(r["id"]),
                "session_id": r["session_id"],
                "category": r["category"],
                "description": r["description"],
                "status": r["status"],
                "created_at": r["created_at"].isoformat(),
                "last_user_msg": r["last_user_msg"],
                "member_name": r["member_name"],
                "member_phone": r["member_phone"],
            }
            for r in rows
        ]


async def update_ticket_status(ticket_id: str, new_status: str) -> bool:
    if new_status not in ("open", "handling", "closed"):
        return False
    pool = get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE tickets SET status = $1 WHERE id = $2",
            new_status, ticket_id,
        )
        # asyncpg 返回 'UPDATE n'
        return result.endswith(" 1")


async def ticket_stats() -> dict:
    """工单统计(给卡片/徽章用)"""
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT status, count(*) AS cnt FROM tickets GROUP BY status"
        )
        dist = {r["status"]: r["cnt"] for r in rows}
        return {
            "open": dist.get("open", 0),
            "handling": dist.get("handling", 0),
            "closed": dist.get("closed", 0),
            "total": sum(dist.values()),
        }
