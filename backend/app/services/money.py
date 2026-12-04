"""混合金额解析：旧文本金额、数值金额与缺失币种统一口径。

工程来款明细里同时存在数值金额（120000）、旧文本金额（"人民币50000元整"）
以及缺币种文本（"30000元（币种待核）"）。直接对字符串求和会抛异常，
把缺币种当 0 或默认人民币又会污染已核小计。本模块只负责把单条金额解析成
带币种和确认状态的结构化结果，跨币种绝不相加，缺币种单独挂待核。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# 币种代码 → 可识别的旧文本/符号写法。
CURRENCY_TOKENS: dict[str, tuple[str, ...]] = {
    "CNY": ("人民币", "RMB", "rmb", "CNY", "cny", "￥", "¥", "元整", "圆整", "元", "圆"),
    "USD": ("美元", "美金", "USD", "usd", "US$", "$"),
    "EUR": ("欧元", "EUR", "eur", "€"),
}
UNKNOWN_CURRENCY = "UNKNOWN"

# 全局按 token 长度降序：保证「美元」(2) 先于「元」(1) 命中，
# 否则 "美元3500" 会因含「元」被误判成人民币。
_ALL_TOKEN_ORDER: list[tuple[str, str]] = sorted(
    ((token, code) for code, tokens in CURRENCY_TOKENS.items() for token in tokens),
    key=lambda pair: len(pair[0]),
    reverse=True,
)

# 原文显式声明币种待核/不明时，即使出现「元」这类弱符号也不得判成人民币。
PENDING_CURRENCY_MARKERS = ("币种待核", "币种不明", "币种缺失", "币种待定", "待核币种", "currency unknown")

# 中文数字（含财务大写）。
_CN_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
    "壹": 1, "贰": 2, "叁": 3, "肆": 4, "伍": 5,
    "陆": 6, "柒": 7, "捌": 8, "玖": 9,
}
_CN_UNITS = {"十": 10, "拾": 10, "百": 100, "佰": 100, "千": 1000, "仟": 1000}
_CN_BIG_UNITS = {"万": 10_000, "萬": 10_000, "亿": 100_000_000, "億": 100_000_000}


@dataclass(frozen=True)
class Money:
    """单条金额的结构化解析结果。

    amount 为 None 表示金额本身无法解析或币种待核——绝不回退成 0；
    currency 为 UNKNOWN 表示原文缺少币种，调用方只能挂待核。
    """

    amount: float | None
    currency: str
    amount_text: str
    currency_confirmed: bool
    verified: bool
    note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "amount": self.amount,
            "currency": self.currency,
            "amount_text": self.amount_text,
            "currency_confirmed": self.currency_confirmed,
            "verified": self.verified,
            "note": self.note,
        }


def _detect_currency(text: str) -> tuple[str, bool]:
    """从原文里识别币种；返回 (币种代码, 币种是否明确)。

    全局最长 token 优先：例如「美元」先于「元」，避免外币被人民币弱符号误匹配。
    """
    lowered = text.casefold()
    if any(marker.casefold() in lowered for marker in PENDING_CURRENCY_MARKERS):
        return UNKNOWN_CURRENCY, False
    for token, code in _ALL_TOKEN_ORDER:
        if token in text:
            return code, True
    return UNKNOWN_CURRENCY, False


def _chinese_number(text: str) -> float | None:
    """解析中文数字（含大写），如 三万二千、伍万元→50000；无法解析返回 None。"""
    if not text or not any(ch in _CN_DIGITS or ch in _CN_UNITS or ch in _CN_BIG_UNITS
                           for ch in text):
        return None
    total = 0.0
    section = 0.0          # 当前万/亿小节内的累计
    number = 0             # 小节内待乘单位的数字
    matched = False
    for ch in text:
        if ch in _CN_DIGITS:
            number = _CN_DIGITS[ch]
            matched = True
        elif ch in _CN_UNITS:
            section += (number or 1) * _CN_UNITS[ch]
            number = 0
            matched = True
        elif ch in _CN_BIG_UNITS:
            section += number
            total = (total + section) * _CN_BIG_UNITS[ch]
            section = 0.0
            number = 0
            matched = True
    if not matched:
        return None
    return total + section + number


def _extract_number(text: str) -> tuple[float | None, str]:
    """从文本中提取金额数值：优先阿拉伯数字，其次中文数字。"""
    digits = ""
    for ch in text:
        if ch.isdigit() or ch in ".,":
            digits += ch
    if digits:
        cleaned = digits.replace(",", "").rstrip(".")
        try:
            return float(cleaned), cleaned
        except ValueError:
            return None, digits
    cn_value = _chinese_number(text)
    if cn_value is not None:
        return cn_value, text.strip()
    return None, text.strip()


def parse_amount(
    value: Any,
    *,
    verified: bool = False,
    currency_hint: str | None = None,
) -> Money:
    """把任意形态的金额解析为 Money。

    - 数值：按币种提示或默认人民币处理，但币种是否确认取决于提示是否明确；
    - 旧文本：从原文识别币种与数值，识别不到的币种挂 UNKNOWN；
    - 缺币种：amount 不参与任何求和，note 说明待核原因。
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return Money(None, UNKNOWN_CURRENCY, "", False, verified, "金额为空，挂待核")

    if isinstance(value, (int, float)):
        if currency_hint and currency_hint != UNKNOWN_CURRENCY:
            return Money(float(value), currency_hint, str(value), True, verified, "")
        # 无数值币种提示时不能擅自当作人民币。
        return Money(float(value), UNKNOWN_CURRENCY, str(value), False, verified,
                     "数值金额缺少币种信息，挂待核")

    text = str(value).strip()
    currency, currency_confirmed = _detect_currency(text)
    if currency_hint and currency_hint != UNKNOWN_CURRENCY:
        currency, currency_confirmed = currency_hint, True
    amount, amount_text = _extract_number(text)
    if amount is None:
        return Money(None, currency, text, currency_confirmed, verified,
                     "文本金额无法解析，挂待核")
    if not currency_confirmed:
        # 关键口径：缺币种不能当 0，也不能默认人民币，金额留在待核区。
        return Money(None, UNKNOWN_CURRENCY, amount_text, False, verified,
                     "币种缺失或不明，金额挂待核")
    return Money(amount, currency, amount_text, True, verified, "")


def confirmed_cny_subtotal(items: list[Money]) -> float:
    """已核人民币实到小计：仅累计币种明确且已复核的 CNY 金额。"""
    return sum(
        item.amount for item in items
        if item.currency == "CNY" and item.currency_confirmed
        and item.verified and item.amount is not None
    )


def known_cny_subtotal(items: list[Money]) -> float:
    """已知人民币金额小计（含尚未复核但币种明确为人民币的项）。"""
    return sum(
        item.amount for item in items
        if item.currency == "CNY" and item.currency_confirmed and item.amount is not None
    )


def pending_items(items: list[Money]) -> list[Money]:
    """待核项：金额无法解析或币种不明，绝不计入任何已核口径。"""
    return [item for item in items if item.amount is None or item.currency == UNKNOWN_CURRENCY]


def safe_number(value: Any) -> float | None:
    """兼容存量口径不一致的字段：纯数值返回 float，混入文本时尽力提取，失败返回 None。"""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    parsed = parse_amount(value)
    return parsed.amount
