<template>
  <section class="page" data-module="fund_review">
    <header class="page-head">
      <div>
        <h2>工程入账复核</h2>
        <p class="page-desc">
          混合金额（数值 / 旧文本 / 缺币种）统一口径核对：待核金额不计零、不默认人民币，
          结转按收据逐张办理，已结款不重复结算。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="refresh" @click="loadAll">刷新复核表</button>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="loadAll">
      <label class="filter-item">
        <span>工程编号</span>
        <input v-model="projectCode" data-testid="project-code" placeholder="如 EN-138" />
      </label>
      <button class="btn primary" type="button" data-testid="query-review" @click="loadAll">读取复核表</button>
    </form>

    <div v-if="errorMessage" class="error-text" data-testid="error">{{ errorMessage }}</div>

    <template v-if="review">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">已核人民币实到小计</span>
          <strong class="stat-value" data-testid="confirmed-cny">{{ review.已核人民币实到小计 }} 元</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">已知人民币金额小计（含未复核）</span>
          <strong class="stat-value">{{ review.已知人民币金额小计 }} 元</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">待核来款</span>
          <strong class="stat-value" data-testid="pending-count">{{ review.待核数量 }} 笔</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">当前实际可用额</span>
          <strong class="stat-value" data-testid="available">{{ review.实际可用额 }} 元</strong>
        </article>
      </div>
      <p class="page-desc" data-testid="review-note">{{ review.说明 }}</p>

      <h3>工程来款明细（三个来源）</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>来款编号</th><th>银行来源</th><th>收据类型</th><th>来款原文</th>
              <th>解析金额</th><th>币种</th><th>已复核</th><th>实际可用额</th><th>待核原因</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="fund in review.来款明细" :key="fund.来款编号" :data-testid="`fund-${fund.来款编号}`">
              <td>{{ fund.来款编号 }}</td>
              <td>{{ fund.银行来源 }}</td>
              <td>{{ fund.收据类型 || '—' }}</td>
              <td>{{ fund.来款原文 }}</td>
              <td>{{ fund.解析.amount === null ? '待核' : fund.解析.amount }}</td>
              <td :data-testid="`currency-${fund.来款编号}`">{{ fund.解析.currency }}</td>
              <td>{{ fund.已复核 ? '是' : '否' }}</td>
              <td :data-testid="`available-${fund.来款编号}`">{{ fund.实际可用额 === null ? '待核（不可记零）' : `${fund.实际可用额} 元` }}</td>
              <td>{{ pendingReason(fund) || '—' }}</td>
              <td class="row-actions">
                <button
                  v-if="fund.解析.currency === 'UNKNOWN'"
                  class="link" type="button"
                  :data-testid="`confirm-currency-${fund.来款编号}`"
                  @click="openCurrency(fund.来款编号)"
                >补币种</button>
                <button
                  v-else
                  class="link" type="button"
                  :data-testid="`correct-${fund.来款编号}`"
                  @click="openCorrect(fund)"
                >更正实到</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <template v-if="settlementView">
      <h3>工程治理结算视图</h3>
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">草稿状态</span>
          <strong class="stat-value" data-testid="draft-status">{{ settlementView.草稿状态 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">可确认设备款一项</span>
          <strong class="stat-value" data-testid="device-confirmable">{{ settlementView.可确认设备款一项 ? '是' : '否' }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">本期申请是否完整</span>
          <strong class="stat-value">{{ settlementView.申请是否完整 ? '完整可结' : '不完整，留待办理' }}</strong>
        </article>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>来款编号</th><th>收据类型</th><th>银行来源</th><th>要求金额</th><th>结转状态</th><th>已结转</th><th>历史已结</th><th>当前可确认</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in settlementView.收据复核" :key="r.来款编号" :data-testid="`receipt-${r.来款编号}`">
              <td>{{ r.来款编号 }}</td>
              <td>{{ r.收据类型 }}</td>
              <td>{{ r.银行来源 }}</td>
              <td>{{ r.要求金额 === null ? '待核' : `${r.要求金额} 元` }}</td>
              <td :data-testid="`status-${r.来款编号}`">{{ r.结转状态 }}</td>
              <td>{{ r.已结转金额 }} 元</td>
              <td>{{ r.已在历史报表结转 ? '是（防重复）' : '否' }}</td>
              <td>{{ r.当前可确认 ? '是' : '否' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="page-actions" style="margin: 12px 0">
        <button class="btn primary" type="button" data-testid="settle" @click="onSettle">办理工程结算</button>
      </div>
      <p v-if="settleMessage" class="page-desc" data-testid="settle-message">{{ settleMessage }}</p>
    </template>

    <div v-if="drafts.length" class="table-scroll" style="margin-top: 16px">
      <h3>结转草稿（两张施工收据同稿）</h3>
      <table class="data-table">
        <thead><tr><th>工程编号</th><th>草稿名称</th><th>状态</th><th>收据数</th><th>已结转记录</th></tr></thead>
        <tbody>
          <tr v-for="d in drafts" :key="d.id" :data-testid="`draft-${d.工程编号}`">
            <td>{{ d.工程编号 }}</td><td>{{ d.草稿名称 }}</td><td>{{ d.status }}</td>
            <td>{{ d.收据.length }}</td><td>{{ d.结转记录.length }} 笔</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="history.length" class="table-scroll" style="margin-top: 16px">
      <h3>历史结转报表（旧一轮已结款回查）</h3>
      <table class="data-table">
        <thead><tr><th>工程编号</th><th>草稿名称</th><th>状态</th><th>结转明细</th></tr></thead>
        <tbody>
          <tr v-for="h in history" :key="h.工程编号" :data-testid="`history-${h.工程编号}`">
            <td>{{ h.工程编号 }}</td><td>{{ h.草稿名称 }}</td><td>{{ h.status }}</td>
            <td>
              <span v-for="(rec, i) in h.结转记录" :key="i" style="margin-right: 12px">
                {{ rec.来款编号 }}：{{ rec.结转金额 }} {{ rec.币种 }}（{{ rec.报表口径 }}）
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 更正实到金额 -->
    <div v-if="correctForm.show" class="modal-backdrop" data-testid="correct-modal">
      <form class="modal" @submit.prevent="submitCorrect">
        <h3>更正来款实到金额（{{ correctForm.code }}）</h3>
        <p class="page-desc">在实际确认前校正旧文本金额；原订单号、币种与已确认回读保留。</p>
        <label class="create-field"><span>银行实到金额（元）</span>
          <input v-model.number="correctForm.amount" type="number" data-testid="correct-amount" required />
        </label>
        <label class="create-field"><span>币种</span>
          <input v-model="correctForm.currency" data-testid="correct-currency" required />
        </label>
        <label class="create-field"><span>更正原因</span>
          <input v-model="correctForm.reason" data-testid="correct-reason" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="correctForm.show = false">取消</button>
          <button class="btn primary" type="submit" data-testid="correct-submit">确认更正</button>
        </div>
      </form>
    </div>

    <!-- 补全币种 -->
    <div v-if="currencyForm.show" class="modal-backdrop" data-testid="currency-modal">
      <form class="modal" @submit.prevent="submitCurrency">
        <h3>补全来款币种（{{ currencyForm.code }}）</h3>
        <p class="page-desc">补全前该笔始终挂待核，不能按零元或人民币计入小计。</p>
        <label class="create-field"><span>币种代码（如 CNY / USD）</span>
          <input v-model="currencyForm.currency" data-testid="currency-input" required />
        </label>
        <label class="create-field"><span>说明</span>
          <input v-model="currencyForm.reason" data-testid="currency-reason" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="currencyForm.show = false">取消</button>
          <button class="btn primary" type="submit" data-testid="currency-submit">补全币种</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  confirmFundCurrency,
  correctFundAmount,
  fetchDrafts,
  fetchReviewTable,
  fetchSettlements,
  fetchSettlementView,
  settleProject,
  type Draft,
  type ReviewFund,
  type ReviewTable,
  type SettlementView,
} from '@/api/fund-review'

const projectCode = ref('EN-138')
const errorMessage = ref('')
const review = ref<ReviewTable | null>(null)
const settlementView = ref<SettlementView | null>(null)
const drafts = ref<Draft[]>([])
const history = ref<Awaited<ReturnType<typeof fetchSettlements>>['items']>([])
const settleMessage = ref('')

const correctForm = reactive({ show: false, code: '', amount: 0, currency: 'CNY', reason: '' })
const currencyForm = reactive({ show: false, code: '', currency: '', reason: '' })

function pendingReason(fund: ReviewFund): string {
  const item = review.value?.待核项.find((p) => p.来款编号 === fund.来款编号)
  return item?.待核原因 ?? (fund.解析.note || '')
}

function openCorrect(fund: ReviewFund) {
  correctForm.show = true
  correctForm.code = fund.来款编号
  correctForm.amount = fund.解析.amount ?? 0
  correctForm.currency = fund.解析.currency === 'UNKNOWN' ? '' : fund.解析.currency
  correctForm.reason = ''
}

function openCurrency(code: string) {
  currencyForm.show = true
  currencyForm.code = code
  currencyForm.currency = ''
  currencyForm.reason = ''
}

async function submitCorrect() {
  errorMessage.value = ''
  try {
    const result = await correctFundAmount(
      correctForm.code, Number(correctForm.amount), correctForm.currency, correctForm.reason,
    )
    settleMessage.value = result.message
    correctForm.show = false
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正失败'
  }
}

async function submitCurrency() {
  errorMessage.value = ''
  try {
    const result = await confirmFundCurrency(
      currencyForm.code, currencyForm.currency, currencyForm.reason,
    )
    settleMessage.value = result.message
    currencyForm.show = false
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '币种补全失败'
  }
}

async function onSettle() {
  errorMessage.value = ''
  try {
    const result = await settleProject(projectCode.value)
    settleMessage.value = result.message
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '结算办理失败'
  }
}

async function loadAll() {
  errorMessage.value = ''
  if (!projectCode.value.trim()) {
    errorMessage.value = '请输入工程编号'
    return
  }
  try {
    const [table, view, draftData, historyData] = await Promise.all([
      fetchReviewTable(projectCode.value.trim()),
      fetchSettlementView(projectCode.value.trim()),
      fetchDrafts(),
      fetchSettlements(),
    ])
    review.value = table
    settlementView.value = view
    drafts.value = draftData.items
    history.value = historyData.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核表读取失败'
  }
}

onMounted(loadAll)
</script>
