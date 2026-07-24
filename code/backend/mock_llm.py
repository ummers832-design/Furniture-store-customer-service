"""
Mock 分类器 - 替代 Dify 的意图分类 + 回答生成

阶段 3 跳过(Dify),用本地关键词 + 模板回答。
实现同样的接口:classify_intent() + generate_answer()
以后接 Dify 时,只要替换这个文件,接口不变。
"""
from __future__ import annotations

import random
from typing import Any


# 5 类意图的关键词词典
INTENT_KEYWORDS: dict[str, list[str]] = {
    "consult": [
        "风格", "材质", "价格", "多少钱", "怎么选", "有什么", "推荐",
        "尺寸", "颜色", "保养", "清洁", "材质是什么", "区别",
    ],
    "order": [
        "订单", "发货", "什么时候到", "物流", "改", "取消", "退",
        "进度", "到了吗", "送", "配送", "签收", "生产",
    ],
    "member": [
        "会员", "积分", "金卡", "银卡", "钻石", "权益", "升级",
        "等级", "怎么升", "兑换", "我的积分",
    ],
    "complain": [
        "划痕", "破损", "质量", "态度", "投诉", "差评", "生气",
        "不行", "有问题", "坏了", "过敏", "退换", "师傅", "服务差",
    ],
    "chitchat": [
        "你好", "在吗", "hi", "hello", "谢谢", "再见", "拜拜",
    ],
}


def classify_intent(message: str) -> tuple[str, float]:
    """
    返回 (intent, confidence)
    intent ∈ {consult, order, member, complain, chitchat}
    """
    msg = message.strip().lower()
    if not msg:
        return "chitchat", 0.5

    scores: dict[str, int] = {k: 0 for k in INTENT_KEYWORDS}
    for intent, keywords in INTENT_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in msg:
                scores[intent] += 1

    best = max(scores, key=scores.get)
    total = sum(scores.values()) or 1
    confidence = round(scores[best] / total, 2) if scores[best] > 0 else 0.3

    if scores[best] == 0:
        return "consult", 0.3  # 没命中任何关键词,默认咨询

    return best, confidence


# ---- 回答模板 ----

# "想要图" 走这条路径 - 文字部分,链接部分由后端 SAMPLE_LINKS 提供
IMAGE_REQUEST_TEMPLATE = (
    "您想看实物图,我理解 🙌\n\n"
    "坦白说,作为文字客服,我手头确实没挂图库接口 — 不像门店导购可以直接拍照挑给您。\n\n"
    "不过下面这几条**实用的看图路径**,对您选款应该最有用:"
)


# 静态"链接卡"清单 — mock 阶段没有真实图库,
# 但前端能拿到一组带文字+URL+缩略色块的卡片,
# 让"想看图"的用户得到真正可点击的引导,而不是空头安慰。
SAMPLE_LINKS: list[dict] = [
    {
        "kind": "product_set",
        "title": "门店实景样板间(高清套图)",
        "subtitle": "三家直营店 60+ 真实场景,可以按户型筛选",
        "url": "https://example.com/furniture/showrooms",
        "badge": "📸 60+ 张",
    },
    {
        "kind": "pdf",
        "title": "2026 春季产品手册(PDF · 86 页)",
        "subtitle": "新品 + 在售款完整尺寸/材质表,13 MB",
        "url": "https://example.com/furniture/catalog-2026-spring.pdf",
        "badge": "📄 86 页",
    },
    {
        "kind": "video",
        "title": "工艺与材质上手实测视频",
        "subtitle": "实木/布艺/真皮 3 段,讲保养避坑",
        "url": "https://example.com/furniture/material-test",
        "badge": "🎬 3 段",
    },
    {
        "kind": "wechat",
        "title": "让导购发您手机",
        "subtitle": "客服可发您 3-5 张实拍,15 分钟内回",
        "url": "wechat:clerk-jiaju",
        "badge": "💬 微信",
    },
]


def _pick_image_links(message: str) -> list[dict]:
    """根据用户问的品类,挑最相关的 3 个链接"""
    msg = message.lower()
    cat = None
    for c in ["沙发", "床", "餐桌", "柜子"]:
        if c in msg:
            cat = c
            break
    # 演示阶段不动排序,真实接产品库时按品类筛
    return SAMPLE_LINKS[:3]


def _greet() -> str:
    return random.choice([
        "您好,我是家具门店的智能客服小家,请问有什么可以帮您?",
        "你好呀~ 有什么想了解的,随时告诉我哦",
        "欢迎光临!需要了解产品、查订单还是其他帮助?",
    ])


def _consult_answer(message: str) -> str:
    msg = message.lower()
    # "想要看图 / 实物图 / 样图" 这种需求 - 走图册分支
    if any(k in msg for k in ["实物", "照片", "图片", "样图", "看图", "图册", "发图", "发个图", "看看什么样", "有图"]):
        return IMAGE_REQUEST_TEMPLATE
    if "沙发" in msg:
        return ("我们有三类沙发:\n"
                "• 北欧风三人沙发(布艺/科技布),¥3800-6800\n"
                "• 意式极简真皮沙发,¥8800-18800\n"
                "• 实木框架中式沙发,¥5200-9800\n"
                "要不要我根据您的客厅面积推荐具体型号?")
    if "床" in msg:
        return ("床的款式推荐:\n"
                "• 1.8m 实木双人床(白橡/胡桃木),¥4200-7200\n"
                "• 1.5m 软靠现代床,¥3500-5500\n"
                "• 定制尺寸可联系门店,加价 15%\n"
                "需要看样品可以来门店,带身份证免费预约专车接送。")
    if "餐桌" in msg:
        return ("餐桌主流材质:\n"
                "• 实木餐桌(白橡/黑胡桃),6 人位 ¥3800 起\n"
                "• 岩板餐桌(可伸缩),6-8 人位 ¥5200 起\n"
                "• 大理石餐桌(天然纹路),¥8800 起\n"
                "对尺寸/风格有具体要求可以告诉我,帮您选款。")
    if "柜子" in msg or "定制" in msg:
        return ("定制柜计价规则:\n"
                "• 投影面积:¥1200-1800/m²(含基础五金)\n"
                "• 抽屉加价:¥280/个\n"
                "• 灯带/拉直器:另算\n"
                "• 30 天内交付,提供 3D 效果图\n"
                "建议到门店量房,免费出方案。")
    if "保养" in msg or "清洁" in msg:
        return ("家具保养小贴士:\n"
                "• 实木家具:每季度打蜡一次,避免阳光直晒\n"
                "• 布艺沙发:每月吸尘,污渍及时用专用清洁剂\n"
                "• 真皮沙发:每季度用皮革护理剂\n"
                "• 避免高温和潮湿环境\n"
                "具体型号有疑问,告诉我产品名我查一下。")
    return ("我们门店主营沙发、床、餐桌、定制柜四大品类,品牌包括北欧风、意式极简、新中式。\n"
            "想问具体哪一类?或者告诉我您的需求(风格/预算/房间大小),我帮您推荐。")


def _order_answer(orders: list[dict]) -> str:
    if not orders:
        return "我没查到您的订单信息,请提供下单手机号,我帮您转人工查询。"
    lines = ["您最近的订单如下:"]
    for o in orders[:3]:
        lines.append(f"• {o['product_name']} - 状态:{o['status']} - 金额:¥{o['amount']}")
    # 算发货时间
    for o in orders[:3]:
        if o["status"] == "已发货" and o.get("shipped_at"):
            lines.append(f"  发货时间:{o['shipped_at'].strftime('%Y-%m-%d')}")
        if o["status"] == "已下单":
            lines.append(f"  当前在生产中,预计 15-20 天后发货")
    lines.append("需要我帮您催促某笔订单,或申请改尺寸/退换吗?")
    return "\n".join(lines)


def _member_answer(member: dict | None) -> str:
    if not member:
        return "您还不是我们的会员哦~ 门店消费满 ¥1000 自动升级银卡,享受 9.5 折 + 免费配送。"
    level_benefits = {
        "普通": "注册即享:每月 1 次免费上门保养预约",
        "银卡": "消费满 ¥1000:9.5 折 + 免费配送 + 生日礼",
        "金卡": "消费满 ¥5000:9 折 + 终身免费保养 + 专属客服",
        "钻石": "消费满 ¥20000:8.5 折 + 1V1 设计师 + 终身上门",
    }
    benefit = level_benefits.get(member["level"], "")
    return (f"尊敬的 {member['name']} 您好,您是【{member['level']}】会员,当前积分 {member['points']}。\n"
            f"您的权益:{benefit}\n"
            f"积分 100 = ¥1,可在门店抵扣或兑换配件。\n"
            f"需要我帮您兑换/查询可换商品,或升级到更高级别吗?")


def _complain_answer(category: str, ticket_id: str) -> str:
    cat_map = {
        "质量问题": "质量问题",
        "物流问题": "物流问题",
        "服务态度": "服务态度",
        "退换货": "退换货",
        "建议": "建议",
    }
    cat = cat_map.get(category, "问题")
    return (f"非常抱歉给您带来不愉快的体验 🙏\n"
            f"已为您建立【{cat}】工单(单号:{ticket_id[:8]}),专属客服会在 2 小时内联系您处理。\n"
            f"如情况紧急,也可直接拨打 400-888-1234 转 VIP 通道。\n"
            f"再次致歉,期待为您解决问题。")


def _chitchat_answer(message: str) -> str:
    msg = message.lower().strip()
    if "你好" in msg or "hi" in msg or "hello" in msg:
        return _greet()
    if "谢谢" in msg:
        return "不客气~ 随时为您服务!"
    if "再见" in msg or "拜拜" in msg:
        return "感谢咨询,期待您到店选购!有需要随时找我~"
    if "在吗" in msg:
        return "在的!您说,需要帮您查什么?"
    return "您好,我是家具门店智能客服小家。请问您想了解产品、查订单,还是有其他问题?"


# ---- 对外接口(和 Dify 客户端同形)----

def generate_answer(
    intent: str,
    message: str,
    business_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """根据意图 + 业务数据生成回答(同步,无 I/O)

    返回: {"answer": "...", "cards": [...]} 或仅 {"answer": "..."}
    business_data 内容:
      - order:   {"orders": [...]}
      - member:  {"member": {...}}
      - complain:{"ticket_id": "..."}
    """
    data = business_data or {}
    result: dict[str, Any] = {}

    if intent == "consult":
        result["answer"] = _consult_answer(message)
    elif intent == "order":
        result["answer"] = _order_answer(data.get("orders", []))
    elif intent == "member":
        result["answer"] = _member_answer(data.get("member"))
    elif intent == "complain":
        cat = data.get("ticket_category", "质量问题")
        tid = data.get("ticket_id", "")
        result["answer"] = _complain_answer(cat, tid)
    elif intent == "chitchat":
        result["answer"] = _chitchat_answer(message)
    else:
        result["answer"] = "抱歉,这个问题我暂时答不上,已为您转人工客服。"

    # 附件卡片:仅"想看图"路径下挂链接
    if "实物" in message or "照片" in message or "图片" in message \
            or "样图" in message or "看图" in message or "图册" in message \
            or "发图" in message or "看看什么样" in message or "有图" in message:
        result["cards"] = _pick_image_links(message)

    return result

