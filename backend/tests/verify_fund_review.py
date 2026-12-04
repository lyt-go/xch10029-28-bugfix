"""工程入账复核/混合金额口径的验收脚本（无第三方依赖，python -I 直接运行）。

用法：WORKBENCH_DB=<临时sqlite> python -I tests/verify_fund_review.py <场景>
场景：incomplete（默认，实到不足额）| complete（补足额后全额结清）
"""
from __future__ import annotations

import os
import sys

# -I 模式下 PYTHONPATH 不生效，显式把 backend 根目录加入模块搜索路径。
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 必须在导入 app 之前指定独立数据库，避免污染本地运行库。
os.environ.setdefault("WORKBENCH_DB", "runtime/verify.sqlite3")
if os.path.exists(os.environ["WORKBENCH_DB"]):
    os.remove(os.environ["WORKBENCH_DB"])

from app.services.money import (  # noqa: E402
    UNKNOWN_CURRENCY,
    confirmed_cny_subtotal,
    known_cny_subtotal,
    parse_amount,
    pending_items,
    safe_number,
)
from app.services.fund_review import fund_review_service as svc  # noqa: E402

SCENARIO = sys.argv[1] if len(sys.argv) > 1 else "incomplete"
failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print(f"[{'PASS' if condition else 'FAIL'}] {name} {detail}")
    if not condition:
        failures.append(name)


# ── 1. 混合金额解析口径 ──────────────────────────────────────────────
m1 = parse_amount(120000, verified=True, currency_hint="CNY")
check("FN-761 数值金额解析为已核人民币", m1.amount == 120000 and m1.currency == "CNY" and m1.verified)

m2 = parse_amount("人民币50000元整", verified=False)
check("FN-762 旧文本解析出50000且人民币", m2.amount == 50000 and m2.currency == "CNY" and not m2.verified)

m3 = parse_amount("30000元（币种待核）", verified=False)
check("FN-763 缺币种挂UNKNOWN且金额不可用", m3.currency == UNKNOWN_CURRENCY and m3.amount is None)
check("缺币种既不是零也不是人民币", m3.amount != 0 and m3.currency != "CNY")

check("中文大写金额可解析", parse_amount("伍万元整").amount == 50000)
check("空金额不回退为零", parse_amount("").amount is None)
check("数值无币种提示挂待核", parse_amount(120000).currency == UNKNOWN_CURRENCY)
check("safe_number 兼容混合文本", safe_number("人民币50000元整") == 50000 and safe_number("乱码") is None)

# ── 2. 复核表小计 ────────────────────────────────────────────────────
review = svc.review_table("EN-138")
check("已知人民币小计为170000（两个CNY项）", review["已知人民币金额小计"] == 170000)
check("当前已核小计仅FN-761的120000", review["已核人民币实到小计"] == 120000)
check("待核2笔（FN-762未复核 + FN-763缺币种）", review["待核数量"] == 2)
check("待核编号正确", {p["来款编号"] for p in review["待核项"]} == {"FN-762", "FN-763"})
check("实际可用额等于已核小计", review["实际可用额"] == 120000)

# Money 列表级聚合函数
all_money = [m1, m2, m3]
check("聚合：已核CNY=120000", confirmed_cny_subtotal(all_money) == 120000)
check("聚合：已知CNY=170000", known_cny_subtotal(all_money) == 170000)
check("聚合：待核仅FN-763口径项", len(pending_items(all_money)) == 1 and pending_items(all_money)[0].currency == UNKNOWN_CURRENCY)

# ── 3. 草稿：两张施工收据同稿 ────────────────────────────────────────
draft = svc.get_draft("EN-138")
check("EN-138存在结转草稿", draft is not None)
check("两张收据在同一份草稿", {r["来款编号"] for r in draft["收据"]} == {"FN-761", "FN-762"})
check("排水施工标记全额50000结清", any(
    r["来款编号"] == "FN-762" and r.get("全额结清") and r["要求金额"] == 50000 for r in draft["收据"]))
duplicate, msg = svc.create_draft("EN-138", "重复稿", ["FN-761"])
check("重复草稿被拒绝", duplicate is None)
no_eng, _ = svc.create_draft("EN-999", "无工程", [])
check("无工程不能建草稿", no_eng is None)

# ── 4. 缺币种不能直接确认实到 ────────────────────────────────────────
rejected, reject_msg = svc.correct_amount("FN-763", 30000)
check("FN-763币种不明禁止确认", rejected is None and "币种" in reject_msg)
confirmed, currency_msg = svc.confirm_currency("FN-763", "USD", "财务核实")
check("FN-763可补全币种", confirmed is not None and confirmed["币种"] == "USD")
review_after_currency = svc.review_table("EN-138")
check("补币种后仍未复核，不计入已核小计", review_after_currency["已核人民币实到小计"] == 120000)
check("补币种后仍在待核列表", any(p["来款编号"] == "FN-763" for p in review_after_currency["待核项"]))

# ── 5. 旧文本50000校正为银行实到（实际确认前）────────────────────────
target_amount = 50000 if SCENARIO == "complete" else 30000
corrected, correct_msg = svc.correct_amount("FN-762", target_amount, currency="CNY", reason="按银行回单")
check("FN-762校正成功", corrected is not None)
check("原订单号仍可回读", corrected["来款编号"] == "FN-762")
check("原币种与已确认回读保留", corrected["币种"] == "CNY" and corrected["已核来款"] is True)
check("旧文本50000留在更正轨迹", corrected["更正轨迹"][0]["原文金额"] == "人民币50000元整")
check("银行来源不丢", corrected["银行来源"] == "中国农业银行宝兴支行")
review = svc.review_table("EN-138")
expected_verified = 120000 + target_amount
check(f"校正后已核小计={expected_verified}", review["已核人民币实到小计"] == expected_verified)

# ── 6. 办理结算 ──────────────────────────────────────────────────────
settle = svc.settle_draft("EN-138", "2026-11")
by_code = {r["来款编号"]: r for r in settle["结转结果"]}
check("设备尾款FN-761足额结转一项", by_code["FN-761"]["处理"] == "已结转" and by_code["FN-761"]["结转金额"] == 120000)
check("设备款带银行来源", by_code["FN-761"].get("银行来源") == "中国建设银行宝兴支行")

if SCENARIO == "incomplete":
    check("排水30000不足50000不记结清", by_code["FN-762"]["处理"] == "留待办理")
    check("草稿因申请不完整留待办理", settle["草稿状态"] == "留待办理")
    # 再结一次：已结的设备款不能再结，排水仍沿原稿待补
    again = svc.settle_draft("EN-138", "2026-12")
    again_by_code = {r["来款编号"]: r for r in again["结转结果"]}
    check("补报后已结款不重复结（跳过）", again_by_code["FN-761"]["处理"] == "跳过")
    check("排水未办项沿原稿继续", again_by_code["FN-762"]["处理"] == "留待办理")
    check("结转记录里设备款仍只有一笔", len([r for r in svc.get_draft("EN-138")["结转记录"] if r["来款编号"] == "FN-761"]) == 1)
else:
    check("排水补足额50000后全额结清", by_code["FN-762"]["处理"] == "已结转")
    check("全部结清草稿置已结转", settle["草稿状态"] == "已结转")

# ── 7. 工程治理结算视图 ──────────────────────────────────────────────
view = svc.engineering_settlement_view("EN-138")
check("结算视图能读到复核表", view["工程入账复核表"]["工程编号"] == "EN-138")
receipt_view = {r["来款编号"]: r for r in view["收据复核"]}
check("设备款历史已结后标记防重复", receipt_view["FN-761"]["已在历史报表结转"] is True)
check("每张收据都带银行来源", all(r["银行来源"] for r in view["收据复核"]))

# ── 8. 历史报表回查（旧一轮已结款）────────────────────────────────────
history = svc.settlement_history()
en109 = next((h for h in history if h["工程编号"] == "EN-109"), None)
check("EN-109旧一轮结算可照原报表查", en109 is not None)
check("历史FN-601金额200000且报表口径保留",
      en109 and en109["结转记录"][0]["来款编号"] == "FN-601"
      and en109["结转记录"][0]["结转金额"] == 200000
      and "报表" in en109["结转记录"][0]["报表口径"])
# 历史已结款不允许再更正
hist_reject, hist_msg = svc.correct_amount("FN-601", 1)
check("历史已结款禁止再更正/再结", hist_reject is None)

# ── 9. 资金工作台与工程详情共用口径（银行来源+实际可用额）──────────────
from app.services.fund_allocate import FundAllocateService  # noqa: E402
fs = FundAllocateService()
workbench = {row["来款编号"]: row for row in fs.review_rows("EN-138")}
check("工作台能找到FN-763银行来源", workbench["FN-763"]["银行来源"])
check("工作台待核项实际可用额为空而非0", workbench["FN-763"]["实际可用额"] is None)
check("工作台FN-761实际可用额120000", workbench["FN-761"]["实际可用额"] == 120000)

print("\n场景:", SCENARIO)
if failures:
    print(f"失败 {len(failures)} 项：{failures}")
    sys.exit(1)
print("全部验收通过")
