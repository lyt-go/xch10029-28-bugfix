import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import RiskDashboard from '@/views/RiskDashboard.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import FundReviewView from '@/views/FundReviewView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/risk', name: 'risk', component: RiskDashboard },
    { path: '/fund_review', name: 'fund-review', component: FundReviewView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router