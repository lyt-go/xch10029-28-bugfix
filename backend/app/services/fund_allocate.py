"""资金拨付领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

来款明细混入旧文本金额（"人民币50000元整"）与缺币种文本，基类的通用列表
保持可回读原文；本服务在列表/详情上叠加结构化复核口径，缺币种挂待核，
绝不把待核金额渲染成 0 或人民币。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.money import UNKNOWN_CURRENCY, parse_amount
from app.store import store

# 可由通用登记接口写入的字段（前三个保持必填）；
# 解析币种/实际可用额/待核原因由 enrich 在读取时派生，不入库，工作台与导出共用同一口径。
LIST_FIELDS = [
    "项目名称", "资金来源", "申请金额", "来款编号", "关联工程编号", "关联工程",
    "银行来源", "批准金额", "来款原文", "币种", "到账金额", "已复核",
    "解析币种", "实际可用额", "待核原因",
    "收据类型", "经办人", "登记日期", "备注说明",
]

# 真正落库的原始字段；派生口径（解析币种/实际可用额/待核原因）不写入，避免污染记录。
WRITABLE_FIELDS = [field for field in LIST_FIELDS
                   if field not in ("解析币种", "实际可用额", "待核原因")]

# 工程入账复核表用来判定来款状态的金额字段，缺币种/旧文本都以「来款原文」为准。
REVIEW_SOURCE_FIELDS = ("来款原文", "到账金额")


class FundAllocateService(BaseModuleService):
    MODULE = "fund_allocate"
    ENTITY = "资金台账"
    OPERATION_TERM = "提交申请"
    ACTION_HOLD = None
    LIST_FIELDS = LIST_FIELDS
    WRITABLE_FIELDS = WRITABLE_FIELDS
    REQUIRED_FIELDS = ["项目名称", "资金来源", "申请金额"]
    STATUS_ORDER = ["待申请", "已申请", "已批准", "已拨付", "已使用"]
    ACTION_RULES = {"提交申请": "已申请", "批准拨付": "已批准", "到账登记": "已拨付", "使用登记": "已使用"}
    NEGATIVE_ACTIONS = []

    # ── 复核口径 ──────────────────────────────────────────────────────
    def parse_fund_money(self, row: dict[str, Any]):
        """把单条来款解析成带币种、确认状态的结构化金额。"""
        raw = next((row.get(field) for field in REVIEW_SOURCE_FIELDS
                    if row.get(field) not in (None, "")), row.get("到账金额"))
        verified = bool(row.get("已复核"))
        hint = row.get("币种") or None
        return parse_amount(raw, verified=verified, currency_hint=hint)

    def enrich(self, row: dict[str, Any]) -> dict[str, Any]:
        """在不改写原字段的前提下，叠加复核口径，供详情页与资金工作台共用。"""
        money = self.parse_fund_money(row)
        enriched = dict(row)
        enriched["解析金额"] = money.amount
        enriched["解析币种"] = money.currency
        enriched["币种已确认"] = money.currency_confirmed
        enriched["已核来款"] = money.verified
        enriched["复核说明"] = money.note
        if money.amount is None or money.currency == UNKNOWN_CURRENCY:
            # 待核项：实际可用额留空（None），不能填 0，也不能默认人民币。
            enriched["实际可用额"] = None
            enriched["待核原因"] = money.note or "币种或金额待核"
        elif not money.verified:
            enriched["实际可用额"] = None
            enriched["待核原因"] = "金额尚未财务复核，暂不可用"
        else:
            enriched["实际可用额"] = money.amount
            enriched["待核原因"] = ""
        return enriched

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        rows, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size)
        return [self.enrich(row) for row in rows], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        row = super().get_entry(entry_id)
        return self.enrich(row) if row else None

    def review_rows(self, project_code: str | None = None) -> list[dict[str, Any]]:
        """工程入账复核表数据源：按工程编号筛出来款并逐条给出复核结论。"""
        rows = store.rows(self.MODULE)
        if project_code:
            rows = [row for row in rows if row.get("关联工程编号") == project_code]
        result = []
        for row in rows:
            money = self.parse_fund_money(row)
            result.append({
                "来款编号": row.get("来款编号", f"FN-{row.get('id')}"),
                "关联工程编号": row.get("关联工程编号", ""),
                "银行来源": row.get("银行来源", ""),
                "收据类型": row.get("收据类型", ""),
                "来款原文": next((row.get(f) for f in REVIEW_SOURCE_FIELDS
                                  if row.get(f) not in (None, "")), ""),
                "解析": money.to_dict(),
                "已复核": money.verified,
                "实际可用额": None if (
                    money.amount is None or money.currency == UNKNOWN_CURRENCY
                    or not money.verified
                ) else money.amount,
            })
        return result

    def pending_review_codes(self, project_code: str) -> list[str]:
        """返回某工程下仍处于待核状态（金额不可用或币种不明）的来款编号。"""
        codes = []
        for row in store.rows(self.MODULE):
            if row.get("关联工程编号") != project_code:
                continue
            money = self.parse_fund_money(row)
            if money.amount is None or money.currency == UNKNOWN_CURRENCY or not money.verified:
                codes.append(row.get("来款编号", f"FN-{row.get('id')}"))
        return codes
