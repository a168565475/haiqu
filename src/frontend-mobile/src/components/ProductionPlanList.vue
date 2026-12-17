<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue'
import { Button as VanButton, Collapse as VanCollapse, CollapseItem as VanCollapseItem, Icon as VanIcon, Progress as VanProgress, ActionSheet as VanActionSheet, Tag as VanTag } from 'vant'
import 'vant/es/button/style'
import 'vant/es/collapse/style'
import 'vant/es/collapse-item/style'
import 'vant/es/icon/style'
import 'vant/es/progress/style'
import 'vant/es/action-sheet/style'
import 'vant/es/tag/style'
import ProductImage from '@/components/ProductImage.vue'
import type { MobilePlan } from '@/types/mobilePlan'
import { mobilePlanSummary, semiReceiptTitle, usesTaskMaterials } from '@/utils/planDisplay'

const props = defineProps<{ plans: MobilePlan[]; mode: 'list' | 'summary'; section: 'issue' | 'report' | 'receipt'; records?: boolean }>()
const emit = defineEmits<{ open: [plan: MobilePlan]; issue: [plan: MobilePlan, taskMetal?: boolean]; report: [plan: MobilePlan]; receiveFinished: [plan: MobilePlan]; receiveSemi: [plan: MobilePlan, taskMetal?: boolean] }>()
const expandedKey = ref('')
const selectedTaskId = ref('')
onDeactivated(() => { selectedTaskId.value = '' })
const groups = computed(() => {
  const byId = new Map<string, MobilePlan[]>()
  for (const plan of props.plans) {
    const id = plan.production_task_id
    const members = byId.get(id)
    if (members) members.push(plan)
    else byId.set(id, [plan])
  }
  return Array.from(byId, ([id, members]) => ({ id, members, plan: members[0]!, summary: mobilePlanSummary(members) }))
})
const selectedTask = computed(() => groups.value.find(group => group.id === selectedTaskId.value))
type PlanAction = 'issue' | 'report' | 'open' | 'receiveFinished' | 'receiveSemi' | 'receiveCutting' | 'receiveSewing'
const selectedAction = ref<PlanAction | null>(null)
const actionLabels: Record<PlanAction, string> = {
  issue: '申请领料', report: '生产报工', open: '查看报工记录', receiveFinished: '成品入库',
  receiveSemi: semiReceiptTitle('METAL'), receiveCutting: semiReceiptTitle('CUTTING'), receiveSewing: semiReceiptTitle('SEWING'),
}
function eligiblePlans(action: PlanAction) {
  return (selectedTask.value?.members ?? []).filter(plan => ({
    issue: plan.can_issue, report: plan.can_open_report, open: plan.can_view_reports,
    receiveFinished: plan.plan_category === 'ASSEMBLY' && plan.can_receive_finished,
    receiveSemi: plan.plan_category === 'METAL' && plan.can_receive_semi,
    receiveCutting: plan.plan_category === 'CUTTING' && plan.can_receive_semi,
    receiveSewing: plan.plan_category === 'SEWING' && plan.can_receive_semi,
  })[action])
}
function sameMetalGroup(action: PlanAction, plan: MobilePlan, other: MobilePlan) {
  return other.plan_category === 'METAL' && (action === 'receiveSemi' || other.workshop.id === plan.workshop.id)
}
function candidates(action: PlanAction) {
  const plans = eligiblePlans(action)
  if (action === 'receiveCutting' || action === 'receiveSewing' || action === 'receiveFinished') return plans.slice(0, 1)
  if (action === 'open') return plans.filter((plan, i) =>
    plans.findIndex(other => other.workshop.id === plan.workshop.id && other.plan_category === plan.plan_category) === i)
  if (action === 'issue' || action === 'receiveSemi') return plans.filter((plan, i) => {
    if (action === 'issue' && usesTaskMaterials(plan.plan_category)) {
      return plans.findIndex(other => other.plan_category === plan.plan_category && other.workshop.id === plan.workshop.id) === i
    }
    return plan.plan_category !== 'METAL' || plans.findIndex(other => sameMetalGroup(action, plan, other)) === i
  })
  if (action !== 'report') return plans
  const seen = new Set<string>()
  return plans.filter(plan => {
    const crafts = plan.reporting_crafts.filter(craft => craft.can_open_report)
    const group = crafts.length === 1 && crafts[0]?.task_group_id
    if (!group) return true
    if (seen.has(group)) return false
    seen.add(group)
    return true
  })
}
const menu = computed(() => {
  const actions: PlanAction[] = []
  if (props.section === 'issue') actions.push('issue')
  if (props.section === 'report') actions.push(props.records ? 'open' : 'report')
  if (props.section === 'receipt') {
    if (selectedTask.value?.members.some(plan => plan.plan_category === 'ASSEMBLY')) actions.push('receiveFinished')
    const categories = new Set(selectedTask.value?.members.map(plan => plan.plan_category))
    if (categories.has('METAL')) actions.push('receiveSemi')
    if (categories.has('CUTTING')) actions.push('receiveCutting')
    if (categories.has('SEWING')) actions.push('receiveSewing')
  }
  return actions.map(action => ({ name: actionLabels[action], action, disabled: !candidates(action).length }))
})
function isMetalTask(action: PlanAction, plan: MobilePlan) {
  return plan.plan_category === 'METAL' && (action === 'issue' || action === 'receiveSemi')
    && eligiblePlans(action).some(other => other !== plan && sameMetalGroup(action, plan, other))
}
function finish(action: PlanAction, plan: MobilePlan) {
  const taskMetal = isMetalTask(action, plan)
  selectedTaskId.value = ''
  const send = {
    issue: () => taskMetal ? emit('issue', plan, true) : emit('issue', plan), report: () => emit('report', plan), open: () => emit('open', plan),
    receiveFinished: () => emit('receiveFinished', plan), receiveSemi: () => taskMetal ? emit('receiveSemi', plan, true) : emit('receiveSemi', plan),
    receiveCutting: () => emit('receiveSemi', plan), receiveSewing: () => emit('receiveSemi', plan),
  }
  send[action]()
}
function choose(action: PlanAction) {
  const plans = candidates(action)
  if (plans.length === 1) finish(action, plans[0]!)
  else if (plans.length) selectedAction.value = action
}
watch(selectedTaskId, () => { selectedAction.value = null }, { flush: 'sync' })
watch(groups, groups => {
  if (!groups.some(group => group.id === selectedTaskId.value)) selectedTaskId.value = ''
})


watch(() => groups.value.map(group => group.id), (keys, previousKeys) => {
  if (!keys.length) {
    expandedKey.value = ''
    return
  }
  if (expandedKey.value && keys.includes(expandedKey.value)) return
  const appending = previousKeys?.length && keys.length >= previousKeys.length
    && previousKeys.every((key, index) => keys[index] === key)
  if (!expandedKey.value && appending) return
  expandedKey.value = keys[0]!
}, { immediate: true })

function handleSummaryKey(event: KeyboardEvent, key: string) {
  if (!(event.target instanceof HTMLElement) || !event.target.classList.contains('van-collapse-item__title')) return
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  expandedKey.value = expandedKey.value === key ? '' : key
}
</script>

<template>
  <div v-if="mode === 'list'" class="production-plan-list plan-list-mode">
    <article v-for="{ id, members, plan, summary } in groups" :key="id" class="plan-list-row" :data-plan-key="plan.key" :data-task-number="plan.task_number" :data-category="plan.plan_category">
      <div class="list-product-header">
        <button type="button" class="plan-open list-product" @click="members.length > 1 ? selectedTaskId = id : emit('open', plan)">
          <ProductImage class="list-photo" :src="summary.image" :alt="summary.name" />
          <span class="product-copy">
            <span class="product-name">{{ summary.name }}</span>
            <span class="product-number">{{ summary.caption || '未设置产品编号' }}</span>
          </span>
        </button>
        <div v-if="section === 'report'" class="list-progress">
          <span>报工进度</span>
          <strong>{{ summary.progress }}</strong>
          <van-progress v-if="summary.percentage !== null" :percentage="Math.min(100, Math.max(0, summary.percentage))" :show-pivot="false" stroke-width="6" />
        </div>
      </div>
      <div class="plan-order"><span>{{ plan.task_number }}</span><van-tag plain type="primary">{{ plan.task_status_display }}</van-tag></div>
      <button v-if="members.length > 1" type="button" class="plan-open product-specification" @click="selectedTaskId = id">{{ [summary.specification, summary.color].filter(Boolean).join(' · ') || '款色明细' }}</button>
      <p v-else class="product-specification">{{ [summary.specification, summary.color].filter(Boolean).join(' · ') || '暂无规格' }}</p>
      <dl class="plan-context">
        <div><dt>所属车间</dt><dd>{{ summary.workshops }}</dd></div>
        <div><dt>计划类别</dt><dd>{{ summary.categories }}</dd></div>
      </dl>
      <dl class="plan-numbers">
        <div><dt>计划数量</dt><dd><template v-for="(amount, index) in summary.quantities" :key="amount.unit">{{ index ? ' / ' : '' }}{{ amount.quantity }} <span>{{ amount.unit }}</span></template></dd></div>
        <div><dt>计划日期</dt><dd class="plan-date">{{ summary.date }}</dd></div>
      </dl>
      <div v-if="members.length > 1" class="plan-select"><van-button type="primary" size="small" plain :aria-label="`选择 ${plan.task_number} 的操作`" @click="selectedTaskId = id">选择</van-button></div>
      <div v-if="members.length > 1 && selectedTaskId === id" class="plan-actions">
        <van-button v-for="option in menu" :key="option.action" type="primary" plain :disabled="option.disabled" @click="choose(option.action)">{{ option.name }}</van-button>
      </div>
      <template v-if="members.length === 1">
      <div class="plan-actions">
        <van-button v-if="section === 'issue'" type="primary" :disabled="!plan.can_issue" @click="emit('issue', plan)">申请领料</van-button>
        <van-button v-if="section === 'report' && !records" type="primary" :disabled="!plan.can_open_report" @click="emit('report', plan)">生产报工</van-button><van-button v-if="records" type="primary" plain :disabled="!plan.can_view_reports" @click="emit('open', plan)">查看报工记录</van-button>
        <van-button v-if="section === 'receipt' && plan.plan_category === 'ASSEMBLY'" plain type="primary" :disabled="!plan.can_receive_finished" @click="emit('receiveFinished', plan)">成品入库</van-button>
        <van-button v-if="section === 'receipt' && ['METAL', 'CUTTING', 'SEWING'].includes(plan.plan_category)" plain type="primary" :disabled="!plan.can_receive_semi" @click="emit('receiveSemi', plan)">{{ semiReceiptTitle(plan.plan_category) }}</van-button>
      </div>
      <p v-if="section === 'issue' && !plan.can_issue && plan.issue_reason" class="plan-unavailable">领料：{{ plan.issue_reason }}</p>
      <p v-if="section === 'report' && !records && !plan.can_report && plan.report_reason" class="plan-unavailable">报工：{{ plan.report_reason }}</p>
      <p v-if="section === 'receipt' && plan.plan_category === 'ASSEMBLY' && !plan.can_receive_finished && plan.finished_receipt_reason" class="plan-unavailable">入库：{{ plan.finished_receipt_reason }}</p>
      <p v-if="section === 'receipt' && ['METAL', 'CUTTING', 'SEWING'].includes(plan.plan_category) && !plan.can_receive_semi && plan.semi_receipt_reason" class="plan-unavailable">入库：{{ plan.semi_receipt_reason }}</p>
      </template>
    </article>
  </div>

  <van-collapse v-else v-model="expandedKey" accordion :border="false" class="production-plan-list plan-summary-mode">
    <van-collapse-item v-for="{ id, members, plan, summary } in groups" :key="id" :name="id" :border="false" :is-link="false" clickable class="plan-summary-item" :class="{ 'is-expanded': expandedKey === id }" :data-plan-key="plan.key" @keydown="handleSummaryKey($event, id)">
      <template #title>
        <div class="summary-heading">
          <div class="plan-order"><span>{{ plan.task_number }}</span><van-tag plain type="primary">{{ plan.task_status_display }}</van-tag></div>
          <span class="summary-disclosure">{{ expandedKey === id ? '收起详情' : '展开详情' }}<van-icon :name="expandedKey === id ? 'arrow-up' : 'arrow-down'" aria-hidden="true" /></span>
        </div>
        <div class="summary-product">
          <h2>{{ summary.name }}</h2>
          <dl><dt>计划数量</dt><dd><template v-for="(amount, index) in summary.quantities" :key="amount.unit">{{ index ? ' / ' : '' }}{{ amount.quantity }} <span>{{ amount.unit }}</span></template></dd></dl>
        </div>
        <div v-if="section === 'report'" class="summary-progress">
          <span>报工进度</span>
          <van-progress v-if="summary.percentage !== null" :percentage="Math.min(100, Math.max(0, summary.percentage))" :show-pivot="false" stroke-width="6" />
          <strong>{{ summary.progress }}</strong>
        </div>
      </template>
      <div class="summary-detail">
        <button type="button" class="plan-open summary-product-detail" @click="members.length > 1 ? selectedTaskId = id : emit('open', plan)">
          <ProductImage :src="summary.image" :alt="summary.name" />
          <span class="product-copy">
            <span class="product-number">{{ summary.caption || '未设置产品编号' }}</span>
            <span class="product-specification">{{ [summary.specification, summary.color].filter(Boolean).join(' · ') || '暂无规格' }}</span>
            <span class="plan-detail-link">{{ members.length > 1 ? '款色明细' : records ? '查看报工记录' : '查看生产计划' }}<van-icon name="arrow" aria-hidden="true" /></span>
          </span>
        </button>
        <dl class="plan-context">
          <div><dt>所属车间</dt><dd>{{ summary.workshops }}</dd></div>
          <div><dt>计划类别</dt><dd>{{ summary.categories }}</dd></div>
        </dl>
        <dl class="summary-date"><dt>计划日期</dt><dd>{{ summary.date }}</dd></dl>
        <div v-if="members.length > 1" class="plan-select"><van-button type="primary" size="small" plain :aria-label="`选择 ${plan.task_number} 的操作`" @click="selectedTaskId = id">选择</van-button></div>
      <div v-if="members.length > 1 && selectedTaskId === id" class="plan-actions">
        <van-button v-for="option in menu" :key="option.action" type="primary" plain :disabled="option.disabled" @click="choose(option.action)">{{ option.name }}</van-button>
      </div>
      <template v-if="members.length === 1">
      <div class="plan-actions">
          <van-button v-if="section === 'issue'" type="primary" :disabled="!plan.can_issue" @click="emit('issue', plan)">申请领料</van-button>
          <van-button v-if="section === 'report' && !records" type="primary" :disabled="!plan.can_open_report" @click="emit('report', plan)">生产报工</van-button><van-button v-if="records" type="primary" plain :disabled="!plan.can_view_reports" @click="emit('open', plan)">查看报工记录</van-button>
          <van-button v-if="section === 'receipt' && plan.plan_category === 'ASSEMBLY'" plain type="primary" :disabled="!plan.can_receive_finished" @click="emit('receiveFinished', plan)">成品入库</van-button>
          <van-button v-if="section === 'receipt' && ['METAL', 'CUTTING', 'SEWING'].includes(plan.plan_category)" plain type="primary" :disabled="!plan.can_receive_semi" @click="emit('receiveSemi', plan)">{{ semiReceiptTitle(plan.plan_category) }}</van-button>
        </div>
        <p v-if="section === 'issue' && !plan.can_issue && plan.issue_reason" class="plan-unavailable">领料：{{ plan.issue_reason }}</p>
        <p v-if="section === 'report' && !records && !plan.can_report && plan.report_reason" class="plan-unavailable">报工：{{ plan.report_reason }}</p>
        <p v-if="section === 'receipt' && plan.plan_category === 'ASSEMBLY' && !plan.can_receive_finished && plan.finished_receipt_reason" class="plan-unavailable">入库：{{ plan.finished_receipt_reason }}</p>
        <p v-if="section === 'receipt' && ['METAL', 'CUTTING', 'SEWING'].includes(plan.plan_category) && !plan.can_receive_semi && plan.semi_receipt_reason" class="plan-unavailable">入库：{{ plan.semi_receipt_reason }}</p>
        </template>
      </div>
    </van-collapse-item>
  </van-collapse>
  <van-action-sheet v-if="selectedTask && selectedAction" :show="true" :title="selectedAction ? actionLabels[selectedAction] : selectedTask.plan.task_number"
    cancel-text="关闭" @update:show="selectedTaskId = ''">
    <div v-if="selectedAction" class="plan-actions">
      <van-button v-for="plan in candidates(selectedAction)" :key="plan.key" @click="finish(selectedAction, plan)">
        <template v-if="selectedAction === 'open'">{{ plan.plan_category_label }} · {{ plan.workshop.name }}</template>
        <template v-else-if="isMetalTask(selectedAction, plan)">整单管材 · {{ plan.workshop.name }}</template>
        <template v-else-if="selectedAction === 'issue' && usesTaskMaterials(plan.plan_category)">{{ plan.plan_category_label }}整单领料 · {{ plan.workshop.name }}</template>
        <template v-else>{{ [plan.product.name, plan.product.color, plan.product.material, plan.product.specification, plan.plan_category_label].filter(Boolean).join(' · ') }} · {{ plan.product.quantity }} {{ plan.product.unit }}</template>
      </van-button>
    </div>
  </van-action-sheet>
</template>

<style scoped>
.production-plan-list { min-width: 0; color: var(--mobile-text); }
.plan-list-mode { border-radius: 12px; background: var(--mobile-surface); }
.plan-list-row { padding: 18px 16px; }
.plan-list-row + .plan-list-row { border-top: 1px solid var(--mobile-border); }
.list-product-header { display: flex; align-items: flex-start; gap: 12px; }
.plan-open { min-width: 0; padding: 0; border: 0; background: none; color: inherit; text-align: left; cursor: pointer; }
.list-product { display: flex; align-items: center; flex: 1; gap: 12px; min-height: 60px; }
.list-product .list-photo { width: 60px; height: 60px; border-radius: 8px; }
.product-copy { display: flex; min-width: 0; flex: 1; flex-direction: column; gap: 4px; overflow-wrap: anywhere; }
.product-name { font-size: 18px; font-weight: 650; line-height: 1.5; }
.product-number { color: var(--mobile-muted); font-size: 14px; line-height: 1.5; }
.list-progress { flex: 0 0 76px; min-width: 0; padding-left: 12px; border-left: 1px solid var(--mobile-border); }
.list-progress > span { display: block; color: var(--mobile-muted); font-size: 13px; }
.list-progress strong { display: block; margin: 4px 0 8px; color: var(--mobile-primary); font-size: 18px; line-height: 1.4; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.plan-order { display: flex; align-items: flex-start; flex-wrap: wrap; gap: 6px 8px; min-width: 0; margin: 12px 0 8px; color: var(--mobile-muted); font-size: 14px; line-height: 1.5; }
.plan-order > span:first-child { min-width: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.plan-order :deep(.van-tag) { max-width: 100%; padding: 2px 6px; border-radius: 4px; font-size: 12px; line-height: 1.5; overflow-wrap: anywhere; }
.product-specification { margin: 0; color: var(--mobile-muted); font-size: 14px; line-height: 1.6; overflow-wrap: anywhere; }
.plan-context, .plan-numbers { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 12px; }
.plan-context { margin: 12px 0; }
.production-plan-list dt { color: var(--mobile-muted); font-size: 13px; line-height: 1.6; }
.production-plan-list dd { margin: 3px 0 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.plan-context dd { font-size: 15px; line-height: 1.5; }
.plan-numbers { margin: 14px 0; padding-top: 12px; border-top: 1px solid var(--mobile-border); }
.plan-numbers dd { font-size: 18px; font-weight: 600; line-height: 1.5; }
.plan-numbers dd > span, .summary-product dd > span { font-size: 14px; font-weight: 400; }
.plan-numbers .plan-date { font-size: 16px; line-height: 1.7; }
.plan-actions { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; }
.plan-select { display: flex; justify-content: flex-end; }
.plan-actions .van-button { min-height: 48px; padding-inline: 8px; font-size: 16px; }
.plan-unavailable { margin: 10px 0 0; color: var(--mobile-muted); font-size: 13px; line-height: 1.65; overflow-wrap: anywhere; }
.plan-summary-item { margin-bottom: 12px; border: 1px solid transparent; border-radius: 12px; background: var(--mobile-surface); }
.plan-summary-item:last-child { margin-bottom: 0; }
.plan-summary-item.is-expanded { border-color: var(--mobile-border); background: var(--mobile-primary-soft); }
.plan-summary-item :deep(.van-collapse-item__title) { display: block; padding: 16px; border-radius: 12px; background: transparent; color: var(--mobile-text); }
.plan-summary-item :deep(.van-collapse-item__content) { padding: 0 16px 16px; background: transparent; color: var(--mobile-text); font-size: 16px; }
.plan-summary-item :deep(.van-collapse-item__title:focus-visible) { outline: 2px solid var(--mobile-primary); outline-offset: 2px; }
.summary-heading { display: flex; align-items: flex-start; flex-wrap: wrap; gap: 8px 12px; }
.summary-heading .plan-order { flex: 1; margin: 0; color: var(--mobile-text); }
.summary-heading .plan-order > span:first-child { font-weight: 600; }
.summary-disclosure { display: inline-flex; align-items: center; gap: 6px; flex-shrink: 0; color: var(--mobile-primary); font-size: 13px; white-space: nowrap; }
.summary-product { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, .8fr); align-items: start; gap: 16px; margin: 14px 0; }
.summary-product h2 { margin: 0; font-size: 18px; line-height: 1.5; font-weight: 650; overflow-wrap: anywhere; }
.summary-product dl { margin: 0; }
.summary-product dd { font-size: 18px; font-weight: 600; line-height: 1.5; }
.summary-progress { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.summary-progress > span { color: var(--mobile-muted); font-size: 13px; }
.summary-progress > .van-progress { min-width: 40px; flex: 1; }
.summary-progress strong { margin-left: auto; color: var(--mobile-primary); font-size: 16px; font-weight: 600; line-height: 1.5; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.summary-detail { padding-top: 16px; border-top: 1px solid var(--mobile-border); }
.summary-product-detail { display: flex; align-items: center; gap: 14px; width: 100%; }
.summary-product-detail .product-number { color: var(--mobile-text); font-size: 16px; font-weight: 600; }
.plan-detail-link { display: inline-flex; align-items: center; gap: 6px; min-height: 32px; color: var(--mobile-primary); font-size: 14px; }
.summary-date { margin: 12px 0 16px; }
.summary-date dd { font-size: 16px; font-weight: 500; }
@media (max-width: 359px) {
  .plan-list-row { padding-inline: 12px; }
  .list-product-header { gap: 8px; }
  .list-product { gap: 8px; }
  .list-progress { flex-basis: 72px; padding-left: 8px; }
  .summary-heading .plan-order { flex-basis: 100%; }
  .summary-disclosure { margin-left: auto; }
  .plan-summary-item :deep(.van-collapse-item__title) { padding-inline: 12px; }
  .plan-summary-item :deep(.van-collapse-item__content) { padding-inline: 12px; }
}
</style>
