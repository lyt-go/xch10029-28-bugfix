import { request } from './client'

/** 工程入账复核表、结转草稿与历史报表的接口封装。 */

export type ParsedMoney = {
  amount: number | null
  currency: string
  amount_text: string
  currency_confirmed: boolean
  verified: boolean
  note: string
}

export type ReviewFund = {
  来款编号: string
  关联工程编号: string
  银行来源: string
  收据类型: string
  来款原文: string
  解析: ParsedMoney
  已复核: boolean
  实际可用额: number | null
}

export type PendingItem = {
  来款编号: string
  银行来源: string
  来款原文: string
  待核原因: string
}

export type ReviewTable = {
  工程编号: string
  来款明细: ReviewFund[]
  已核人民币实到小计: number
  已知人民币金额小计: number
  待核项: PendingItem[]
  待核数量: number
  实际可用额: number
  说明: string
}

export type ReceiptReview = {
  来款编号: string
  收据类型: string
  银行来源: string
  要求金额: number | null
  结转状态: string
  已结转金额: number
  已在历史报表结转: boolean
  当前可确认: boolean
}

export type SettlementView = {
  工程编号: string
  工程入账复核表: ReviewTable
  可确认设备款一项: boolean
  收据复核: ReceiptReview[]
  草稿状态: string
  申请是否完整: boolean
}

export type SettleResult = {
  ok: boolean
  工程编号: string
  草稿状态: string
  已核人民币实到小计: number
  待核数量: number
  结转结果: {
    来款编号: string
    收据类型: string
    处理: string
    原因?: string
    结转金额?: number
    银行来源?: string
  }[]
  结转记录: Record<string, unknown>[]
  message: string
}

export type Draft = {
  id: number
  kind: string
  工程编号: string
  草稿名称: string
  status: string
  收据: Record<string, unknown>[]
  结转记录: Record<string, unknown>[]
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error('工程复核数据读取失败')
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))) as { detail?: string }
    throw new Error(detail.detail ?? '操作未被接受')
  }
  return (await response.json()) as T
}

export function fetchReviewTable(projectCode: string): Promise<ReviewTable> {
  return getJson(`/api/fund_review/projects/${encodeURIComponent(projectCode)}/review`)
}

export function fetchSettlementView(projectCode: string): Promise<SettlementView> {
  return getJson(`/api/fund_review/projects/${projectCode}/settlement-view`)
}

export function fetchDrafts(): Promise<{ total: number; items: Draft[] }> {
  return getJson('/api/fund_review/drafts')
}

export function fetchSettlements(projectCode?: string): Promise<{
  total: number
  items: { 工程编号: string; 草稿名称: string; status: string; 结转记录: Record<string, unknown>[] }[]
}> {
  const query = projectCode ? `?project_code=${encodeURIComponent(projectCode)}` : ''
  return getJson(`/api/fund_review/settlements${query}`)
}

export function correctFundAmount(
  fundCode: string,
  actualAmount: number,
  currency: string,
  reason: string,
): Promise<{ ok: boolean; message: string }> {
  return postJson(`/api/fund_review/funds/${encodeURIComponent(fundCode)}/correct`, {
    实到金额: actualAmount,
    币种: currency,
    原因: reason,
  })
}

export function confirmFundCurrency(
  fundCode: string,
  currency: string,
  reason: string,
): Promise<{ ok: boolean; message: string }> {
  return postJson(`/api/fund_review/funds/${encodeURIComponent(fundCode)}/confirm-currency`, {
    币种: currency,
    原因: reason,
  })
}

export function settleProject(projectCode: string, period?: string): Promise<SettleResult> {
  return postJson(`/api/fund_review/projects/${encodeURIComponent(projectCode)}/settle`, {
    结转期: period ?? '',
  })
}

export function createDraft(
  projectCode: string,
  receiptCodes: string[],
  draftName = '',
): Promise<{ ok: boolean; message: string }> {
  return postJson(`/api/fund_review/projects/${encodeURIComponent(projectCode)}/drafts`, {
    工程编号: projectCode,
    收据编号: receiptCodes,
    草稿名称: draftName,
  })
}
