-- 家具门店智能客服 Demo - PostgreSQL Schema
-- 编码:UTF8,所有字段用 TEXT 避免中文乱码

-- 启用 uuid 生成(如果没有)
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. 会员
CREATE TABLE IF NOT EXISTS members (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    phone         text UNIQUE NOT NULL,
    name          text NOT NULL,
    level         text NOT NULL CHECK (level IN ('普通', '银卡', '金卡', '钻石')),
    points        int  NOT NULL DEFAULT 0,
    created_at    timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE  members IS '会员表 - 用于 member 意图查询';
COMMENT ON COLUMN members.level IS '普通 / 银卡 / 金卡 / 钻石';

-- 2. 订单
CREATE TABLE IF NOT EXISTS orders (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    member_id     uuid NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    product_name  text NOT NULL,
    category      text NOT NULL CHECK (category IN ('沙发', '床', '餐桌', '柜子')),
    status        text NOT NULL CHECK (status IN ('已下单', '生产中', '已发货', '配送中', '已签收', '已取消')),
    ordered_at    timestamptz NOT NULL DEFAULT now(),
    shipped_at    timestamptz,
    delivered_at  timestamptz,
    amount        numeric(10,2) NOT NULL DEFAULT 0,
    notes         text
);

CREATE INDEX IF NOT EXISTS idx_orders_member_id ON orders(member_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);

COMMENT ON TABLE  orders IS '订单表 - 用于 order 意图查询';
COMMENT ON COLUMN orders.category IS '沙发 / 床 / 餐桌 / 柜子';
COMMENT ON COLUMN orders.status IS '已下单 / 生产中 / 已发货 / 配送中 / 已签收 / 已取消';

-- 3. 会话日志
CREATE TABLE IF NOT EXISTS conversations (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id    text NOT NULL,
    user_id       text NOT NULL,
    role          text NOT NULL CHECK (role IN ('user', 'assistant')),
    content       text NOT NULL,
    intent        text,
    latency_ms    int,
    cached        boolean NOT NULL DEFAULT false,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_conv_session_id ON conversations(session_id);
CREATE INDEX IF NOT EXISTS idx_conv_user_id ON conversations(user_id);
CREATE INDEX IF NOT EXISTS idx_conv_created_at ON conversations(created_at DESC);

COMMENT ON TABLE conversations IS '会话日志 - 每次 user/assistant 交互一条';

-- 4. 反馈
CREATE TABLE IF NOT EXISTS feedback (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    rating        int NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment       text,
    created_at    timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE  feedback IS '反馈表 - 1=很差, 2=较差, 3=还可以, 4=挺有用, 5=非常棒';

-- 幂等升级:把老约束 IN (1,-1) 换成 BETWEEN 1 AND 5
-- 启动 init_pool 会自动执行这段;PG 支持 DROP CONSTRAINT IF EXISTS,无副作用
-- 老 -1 数据会被映射为 1(差评近似给正面,接受),纯粹演示用
UPDATE feedback SET rating = 1 WHERE rating = -1;
ALTER TABLE feedback DROP CONSTRAINT IF EXISTS feedback_rating_check;
ALTER TABLE feedback ADD CONSTRAINT feedback_rating_check CHECK (rating BETWEEN 1 AND 5);

-- 5. 工单
CREATE TABLE IF NOT EXISTS tickets (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id    text NOT NULL,
    member_id     uuid REFERENCES members(id) ON DELETE SET NULL,
    category      text NOT NULL CHECK (category IN ('质量问题', '物流问题', '服务态度', '退换货', '建议')),
    description   text NOT NULL,
    status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'handling', 'closed')),
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_tickets_session_id ON tickets(session_id);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
