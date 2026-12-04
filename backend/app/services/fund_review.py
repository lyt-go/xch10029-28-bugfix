"""工程入账复核与结转领域服务。

资金核对口径：
- 已核人民币实到小计只累计「币种明确 + 已复核」的 CNY 来款；
- 缺币种（UNKNOWN）与未复核金额一律挂待核，不能当 0，也不能默认人民币；
- 旧文本金额在实际确认前可按银行实到更正，原订单号、币种、已确认回读保持可用；
- 结转按收据逐张办理：已结转的同款不重复结，不足额的收据不记结清，
  整张申请不完整时把草稿继续留待办理。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.fund_allocate import FundAllocateService
from app.services.money import (
    UNKNOWN_CURRENCY,
    confirmed_cny_subtotal,
    known_cny_subtotal,
    parse_amount,
)
from app.store import store

MODULE = "fund_review"
FUND_MODULE = "fund_allocate"
ENGINEERING_MODULE = "engineering_treat"


class FundReviewService:
    """复核表为只读派生视图；草稿与结转记录落在 fund_review 模块。"""

    def __init__(self) -> None:
        self.funds = FundAllocateService()

    # ── 工程入账复核表 ────────────────────────────────────────────────
    def review_table(self, project_code: str) -> dict[str, Any]:
        rows = [
            item for item in self.funds.review_rows(project_code)
            if item["关联工程编号"] == project_code
        ]
        parsed = [parse_amount(
            item["来款原文"],
            verified=item["已复核"],
            currency_hint=None if item["解析"]["currency"] == UNKNOWN_CURRENCY
            else item["解析"]["currency"],
        ) for item in rows]

        confirmed_cny = confirmed_cny_subtotal(parsed)
        known_cny = known_cny_subtotal(parsed)
        pending = []
        for item, money in zip(rows, parsed):
            if money.amount is None or money.currency == UNKNOWN_CURRENCY:
                pending.append({
                    "来款编号": item["来款编号"],
                    "银行来源": item["银行来源"],
                    "来款原文": item["来款原文"],
                    "待核原因": money.note or "币种或金额待核",
                })
            elif not money.verified:
                pending.append({
                    "来款编号": item["来款编号"],
                    "银行来源": item["银行来源"],
                    "来款原文": item["来款原文"],
                    "待核原因": "金额尚未财务复核，暂不计入已核小计",
                })

        # 现在能确认多少钱：只回答已核 CNY；待核金额单列，绝不并入。
        return {
            "工程编号": project_code,
            "来款明细": rows,
            "已核人民币实到小计": confirmed_cny,
            "已知人民币金额小计": known_cny,
            "待核项": pending,
            "待核数量": len(pending),
            "实际可用额": confirmed_cny,
            "说明": (
                f"当前可确认已核来款 {confirmed_cny:.0f} 元（人民币）；"
                f"{len(pending)} 笔来款挂待核，不计入小计，不能按零元或人民币处理"
            ),
        }

    # ── 结转草稿 ──────────────────────────────────────────────────────
    def list_drafts(self) -> list[dict[str, Any]]:
        return [row for row in store.rows(MODULE) if row.get("kind") == "draft"]

    def get_draft(self, project_code: str) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows(MODULE)
             if row.get("kind") == "draft" and row.get("工程编号") == project_code),
            None,
        )

    def _find_fund(self, fund_code: str) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows(FUND_MODULE) if row.get("来款编号") == fund_code),
            None,
        )

    def create_draft(
        self, project_code: str, draft_name: str, receipt_codes: list[str]
    ) -> tuple[dict[str, Any] | None, str]:
        """把同一工程的多张施工收据放进同一份结转草稿，沿用原稿继续。"""
        with store.edit(MODULE):
            if self.get_draft(project_code) is not None:
                return None, f"工程 {project_code} 已存在结转草稿，应沿原稿继续办理"
            engineering = next(
                (row for row in store.rows(ENGINEERING_MODULE)
                 if row.get("工程编号") == project_code),
                None,
            )
            if engineering is None:
                return None, f"工程 {project_code} 不存在，无法建立结转草稿"
            receipts = []
            for code in receipt_codes:
                fund = self._find_fund(code)
                if fund is None:
                    return None, f"来款 {code} 不存在，不能加入结转草稿"
                if fund.get("关联工程编号") != project_code:
                    return None, f"来款 {code} 不属于工程 {project_code}"
                receipts.append({
                    "来款编号": code,
                    "收据类型": fund.get("收据类型", ""),
                    "要求金额": self._requirement_amount(fund),
                    "币种": fund.get("币种") or UNKNOWN_CURRENCY,
                    "银行来源": fund.get("银行来源", ""),
                    "全额结清": fund.get("收据类型") == "排水施工",
                    "结转状态": "待办理",
                    "已结转金额": 0,
                })
            rows = store.rows(MODULE)
            draft = {
                "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
                "kind": "draft",
                "工程编号": project_code,
                "关联工程": f"engineering_treat-{engineering['id']}",
                "草稿名称": draft_name or f"{project_code}工程来款结转草稿",
                "status": "待办理",
                "收据": receipts,
                "结转记录": [],
                "备注说明": "按原稿建立，待工程入账复核表确认后逐张结转",
            }
            rows.append(draft)
            return draft, "结转草稿已建立，两张收据在同一份草稿内"

    @staticmethod
    def _requirement_amount(fund: dict[str, Any]) -> float | None:
        """收据要求金额取申请/批准口径（旧订单金额），缺币种时为 None。"""
        for field in ("批准金额", "申请金额"):
            value = fund.get(field)
            if value not in (None, ""):
                money = parse_amount(value, currency_hint=fund.get("币种") or None)
                if money.amount is not None and money.currency != UNKNOWN_CURRENCY:
                    return money.amount
        return None

    # ── 旧文本金额更正（实际确认前）────────────────────────────────────
    def correct_amount(
        self, fund_code: str, actual_amount: float, *, currency: str | None = None,
        reason: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """把旧文本金额校正为银行实到；原订单号、币种及已确认来款回读保持可用。"""
        with store.edit(FUND_MODULE):
            fund = self._find_fund(fund_code)
            if fund is None:
                return None, f"来款 {fund_code} 不存在"
            # 已经结转的同款不能在补报后再改、再结。
            settled = self._settled_codes()
            if fund_code in settled:
                return None, f"来款 {fund_code} 已在结转报表中结清，不能再更正"
            original_text = fund.get("来款原文")
            original_amount = self.funds.parse_fund_money(fund)
            target_currency = (currency or fund.get("币种") or "").strip()
            if not target_currency or target_currency == UNKNOWN_CURRENCY:
                return None, f"来款 {fund_code} 币种仍不明确，需先补全币种才能确认实到"
            # 原订单/币种/已确认回读字段全部保留，只新增更正轨迹。
            fund.setdefault("更正轨迹", []).append({
                "更正时间": date.today().isoformat(),
                "原文金额": original_text,
                "原文解析": original_amount.to_dict(),
                "更正后实到": actual_amount,
                "币种": target_currency,
                "原因": reason or "按银行实到更正旧文本金额",
            })
            fund["来款原文"] = f"{target_currency} {actual_amount:.0f}元（银行实到）"
            fund["币种"] = target_currency
            fund["到账金额"] = actual_amount
            fund["已复核"] = True
            fund["abnormal"] = False
            fund["pending"] = False
            return self.funds.enrich(fund), (
                f"来款 {fund_code} 已由旧文本「{original_text}」更正为实到 "
                f"{actual_amount:.0f} 元，原订单与币种仍可回读"
            )

    def confirm_currency(
        self, fund_code: str, currency: str, reason: str = ""
    ) -> tuple[dict[str, Any] | None, str]:
        """补全缺币种来款的币种；补全前该笔始终挂待核。"""
        with store.edit(FUND_MODULE):
            fund = self._find_fund(fund_code)
            if fund is None:
                return None, f"来款 {fund_code} 不存在"
            if fund_code in self._settled_codes():
                return None, f"来款 {fund_code} 已结转，不能再补币种"
            money = self.funds.parse_fund_money(fund)
            fund.setdefault("更正轨迹", []).append({
                "更正时间": date.today().isoformat(),
                "原文金额": fund.get("来款原文"),
                "补全币种": currency,
                "原因": reason or "财务补全来款币种",
            })
            fund["币种"] = currency
            # 币种补全后金额仍需财务复核，确认前不计入已核小计。
            fund["已复核"] = False
            fund["pending"] = True
            return self.funds.enrich(fund), (
                f"来款 {fund_code} 币种补全为 {currency}，金额 {money.amount_text} 仍待复核"
            )

    # ── 工程治理办理结算：读取复核表后逐张结转 ─────────────────────────
    def settle_draft(self, project_code: str, period: str | None = None) -> dict[str, Any]:
        """办理工程结算。

        规则：
        1. 读取工程入账复核表，只有已核 CNY 来款可用于结转；
        2. 已结转的同款跳过，保证补报后不重复结；
        3. 设备尾款足额即可确认一项；排水施工必须全额，不足额留待办理；
        4. 缺币种/未复核来款挂待核，整张申请不完整时草稿继续留待办理。
        """
        with store.edit(MODULE):
            draft = self.get_draft(project_code)
            if draft is None:
                return {"ok": False, "message": f"工程 {project_code} 没有结转草稿",
                        "工程编号": project_code, "结转结果": []}
            review = self.review_table(project_code)
            verified = {
                item["来款编号"]: item
                for item in review["来款明细"]
                if item["已复核"] and item["解析"]["currency"] == "CNY"
                and item["解析"]["amount"] is not None
            }
            already = self._settled_codes()
            results: list[dict[str, Any]] = []
            period = period or date.today().strftime("%Y-%m")
            any_pending = False

            for receipt in draft["收据"]:
                code = receipt["来款编号"]
                if code in already or receipt.get("结转状态") == "已结转":
                    # 幂等：旧一轮已结过的款照原报表查，不再结第二次。
                    results.append({
                        "来款编号": code, "收据类型": receipt.get("收据类型"),
                        "处理": "跳过", "原因": "该来款已在历史报表结转，不重复结算",
                    })
                    continue
                fund = self._find_fund(code)
                money = self.funds.parse_fund_money(fund) if fund else None
                if money is None or money.amount is None or money.currency == UNKNOWN_CURRENCY:
                    any_pending = True
                    receipt["结转状态"] = "待办理"
                    results.append({
                        "来款编号": code, "收据类型": receipt.get("收据类型"),
                        "处理": "留待办理", "原因": "币种或金额待核，不能记作已结",
                    })
                    continue
                if not money.verified:
                    any_pending = True
                    receipt["结转状态"] = "待办理"
                    results.append({
                        "来款编号": code, "收据类型": receipt.get("收据类型"),
                        "处理": "留待办理", "原因": "来款尚未财务复核，按原稿继续",
                    })
                    continue

                requirement = receipt.get("要求金额")
                full_required = bool(receipt.get("全额结清"))
                if full_required and requirement is not None and money.amount < requirement:
                    # 排水施工不足额：不能记结清，未办项沿原稿继续。
                    any_pending = True
                    receipt["结转状态"] = "待补款"
                    results.append({
                        "来款编号": code, "收据类型": receipt.get("收据类型"),
                        "处理": "留待办理",
                        "原因": (
                            f"实到 {money.amount:.0f} 元不足收据全额 {requirement:.0f} 元，"
                            "不能记结清，沿原稿继续待补"
                        ),
                        "实到金额": money.amount, "要求金额": requirement,
                    })
                    continue

                # 足额且已核：确认结转（设备尾款一项或其他普通收据）。
                receipt["结转状态"] = "已结转"
                receipt["已结转金额"] = money.amount
                record = {
                    "来款编号": code,
                    "收据类型": receipt.get("收据类型"),
                    "币种": money.currency,
                    "结转金额": money.amount,
                    "银行来源": receipt.get("银行来源", ""),
                    "结转期": period,
                    "结转时间": date.today().isoformat(),
                    "报表口径": f"{project_code} {period}工程结算报表",
                }
                draft.setdefault("结转记录", []).append(record)
                results.append({
                    "来款编号": code, "收据类型": receipt.get("收据类型"),
                    "处理": "已结转", "结转金额": money.amount,
                    "银行来源": receipt.get("银行来源", ""),
                })

            draft["status"] = "留待办理" if any_pending else "已结转"
            return {
                "ok": True,
                "工程编号": project_code,
                "草稿状态": draft["status"],
                "已核人民币实到小计": review["已核人民币实到小计"],
                "待核数量": review["待核数量"],
                "结转结果": results,
                "结转记录": draft.get("结转记录", []),
                "message": (
                    "本期申请不完整，草稿继续留待办理" if any_pending
                    else "全部收据已结转完成"
                ),
            }

    def _settled_codes(self) -> set[str]:
        """跨全部草稿/历史报表收集已结转来款编号，用于防重复结算。"""
        codes: set[str] = set()
        for row in store.rows(MODULE):
            for record in row.get("结转记录", []):
                if record.get("来款编号"):
                    codes.add(record["来款编号"])
            for receipt in row.get("收据", []):
                if receipt.get("结转状态") == "已结转":
                    codes.add(receipt["来款编号"])
        return codes

    # ── 工程治理侧读取：结算前能确认多少、能否办理 ─────────────────────
    def engineering_settlement_view(self, project_code: str) -> dict[str, Any]:
        review = self.review_table(project_code)
        draft = self.get_draft(project_code)
        settled = self._settled_codes()
        confirmed_receipts = []
        if draft:
            for receipt in draft.get("收据", []):
                code = receipt["来款编号"]
                verified_fund = next(
                    (item for item in review["来款明细"] if item["来款编号"] == code),
                    None,
                )
                confirmed_receipts.append({
                    "来款编号": code,
                    "收据类型": receipt.get("收据类型"),
                    "银行来源": receipt.get("银行来源"),
                    "要求金额": receipt.get("要求金额"),
                    "结转状态": receipt.get("结转状态"),
                    "已结转金额": receipt.get("已结转金额", 0),
                    "已在历史报表结转": code in settled,
                    "当前可确认": bool(
                        verified_fund and verified_fund["已复核"]
                        and verified_fund["解析"]["currency"] == "CNY"
                        and verified_fund["解析"]["amount"] is not None
                    ),
                })
        return {
            "工程编号": project_code,
            "工程入账复核表": review,
            "可确认设备款一项": any(
                item["收据类型"] == "设备尾款" and item["当前可确认"]
                and not item["已在历史报表结转"]
                for item in confirmed_receipts
            ),
            "收据复核": confirmed_receipts,
            "草稿状态": draft.get("status") if draft else "无草稿",
            "申请是否完整": review["待核数量"] == 0 and all(
                item["结转状态"] == "已结转" or item["已在历史报表结转"]
                for item in confirmed_receipts
            ),
        }

    def settlement_history(self, project_code: str | None = None) -> list[dict[str, Any]]:
        """旧一轮已结款照原报表回查。"""
        history = []
        for row in store.rows(MODULE):
            records = row.get("结转记录", [])
            if not records:
                continue
            if project_code and row.get("工程编号") != project_code:
                continue
            history.append({
                "工程编号": row.get("工程编号"),
                "草稿名称": row.get("草稿名称"),
                "status": row.get("status"),
                "结转记录": records,
            })
        return history


fund_review_service = FundReviewService()
