"""工程入账复核与结转接口。

这些固定路径必须在通用资源路由 /api/{module} 之前注册，
否则 "fund_review" 会被当成普通模块名而落入动态路由。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.fund_review import fund_review_service

router = APIRouter(prefix="/api/fund_review", tags=["工程入账复核"])


class DraftPayload(BaseModel):
    project_code: str = Field(alias="工程编号")
    draft_name: str = Field(default="", alias="草稿名称")
    receipt_codes: list[str] = Field(default_factory=list, alias="收据编号")

    model_config = {"populate_by_name": True}


class CorrectPayload(BaseModel):
    actual_amount: float = Field(alias="实到金额")
    currency: str | None = Field(default=None, alias="币种")
    reason: str = Field(default="", alias="原因")

    model_config = {"populate_by_name": True}


class CurrencyPayload(BaseModel):
    currency: str = Field(alias="币种")
    reason: str = Field(default="", alias="原因")

    model_config = {"populate_by_name": True}


class SettlePayload(BaseModel):
    period: str | None = Field(default=None, alias="结转期")

    model_config = {"populate_by_name": True}


@router.get("/projects/{project_code}/review")
def get_review_table(project_code: str) -> dict[str, Any]:
    """工程入账复核表：现在能确认多少钱、哪些来款挂待核。"""
    return fund_review_service.review_table(project_code)


@router.get("/projects/{project_code}/settlement-view")
def get_settlement_view(project_code: str) -> dict[str, Any]:
    """工程治理办理结算前读取：可确认的设备款与申请完整性。"""
    return fund_review_service.engineering_settlement_view(project_code)


@router.get("/drafts")
def list_drafts() -> dict[str, Any]:
    drafts = fund_review_service.list_drafts()
    return {"total": len(drafts), "items": drafts}


@router.post("/projects/{project_code}/drafts")
def create_draft(project_code: str, payload: DraftPayload) -> dict[str, Any]:
    draft, message = fund_review_service.create_draft(
        project_code, payload.draft_name, payload.receipt_codes)
    if draft is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": draft}


@router.post("/funds/{fund_code}/correct")
def correct_fund(fund_code: str, payload: CorrectPayload) -> dict[str, Any]:
    """实际确认前把旧文本金额校正为银行实到，原订单/币种/回读保留。"""
    entry, message = fund_review_service.correct_amount(
        fund_code, payload.actual_amount, currency=payload.currency, reason=payload.reason)
    if entry is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": entry}


@router.post("/funds/{fund_code}/confirm-currency")
def confirm_currency(fund_code: str, payload: CurrencyPayload) -> dict[str, Any]:
    """补全缺币种来款的币种；补全前该笔只能挂待核。"""
    entry, message = fund_review_service.confirm_currency(
        fund_code, payload.currency, reason=payload.reason)
    if entry is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": entry}


@router.post("/projects/{project_code}/settle")
def settle_draft(project_code: str, payload: SettlePayload) -> dict[str, Any]:
    """办理工程结算：逐张收据结转，不足额留待，已结款不重复。"""
    return fund_review_service.settle_draft(project_code, payload.period)


@router.get("/settlements")
def settlement_history(project_code: str | None = None) -> dict[str, Any]:
    """历史结转报表回查（含上一轮已结款）。"""
    items = fund_review_service.settlement_history(project_code)
    return {"total": len(items), "items": items}
