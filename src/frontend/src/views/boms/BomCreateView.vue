<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AxiosError } from 'axios'
import { ElMessage } from 'element-plus'

import { createBom, fetchBomOptions, fetchBoms } from '@/api/boms'
import { productEntryUnitName } from '@/utils/productEntryDraft'
import type {
  Bom,
  BomWebCreationMethod,
  BomOptions,
  BomProductionTaskProduct,
} from '@/types/bom'

const router = useRouter()
const route = useRoute()
const wizardSteps = [1, 2, 3] as const

const options = ref<BomOptions | null>(null)
const optionsLoading = ref(false)
const submitting = ref(false)
const currentStep = ref<1 | 2 | 3>(1)
const selectedProductId = ref('')
const taskSearchProductId = ref('')
const taskSearchKeyword = ref('')
const remoteTaskProducts = ref<BomProductionTaskProduct[]>([])
const selectedTaskProductSnapshot = ref<BomProductionTaskProduct | null>(null)
const taskSearchLoading = ref(false)
const requestedCreationMethod = String(route.query.method || '').toUpperCase()
const creationMethod = ref<BomWebCreationMethod>(requestedCreationMethod === 'COPY' ? 'COPY' : 'BLANK')
const selectedHistoryBom = ref<{ bom: Bom; label: string } | null>(null)
const historySearchResults = ref<Bom[] | null>(null)
const historySearchLoading = ref(false)
const historyHasMoreResults = ref(false)
let historySearchRequestId = 0
const quantityDifferenceReason = ref('')
const methodCards: Array<{ value: BomWebCreationMethod; title: string; description: string }> = [
  { value: 'BLANK', title: '空白建立', description: '只带出任务与产品信息，手工新增物料' },
  { value: 'COPY', title: '复制历史 BOM', description: '选择历史 BOM，复制结构后再调整' },
]

const selectedProduct = computed(() => (
  allTaskProducts.value.find((item) => item.id === selectedProductId.value) || null
))

const allTaskProducts = computed(() => {
  const products = new Map<string, BomProductionTaskProduct>()
  for (const item of options.value?.production_task_products || []) {
    if (!item.existing_bom_count) products.set(item.id, item)
  }
  for (const item of remoteTaskProducts.value) {
    if (!item.existing_bom_count) products.set(item.id, item)
  }
  if (selectedTaskProductSnapshot.value && !selectedTaskProductSnapshot.value.existing_bom_count) {
    products.set(selectedTaskProductSnapshot.value.id, selectedTaskProductSnapshot.value)
  }
  return Array.from(products.values())
})

function matchesTaskSearch(item: BomProductionTaskProduct, keyword: string) {
  const normalizedKeyword = keyword.trim().toLowerCase()
  if (!normalizedKeyword) return true
  return [item.task_number, item.order_number, item.product_number, item.product_code, item.product_name]
    .some((value) => String(value || '').toLowerCase().includes(normalizedKeyword))
}

const taskCandidates = computed(() => (
  allTaskProducts.value
))

const taskSearchOptions = computed(() => (
  taskCandidates.value.filter((item) => matchesTaskSearch(item, taskSearchKeyword.value)).slice(0, 50)
))

const filteredProducts = computed(() => {
  const matchedProducts = taskCandidates.value.filter((item) => matchesTaskSearch(item, taskSearchKeyword.value))
  if (taskSearchKeyword.value.trim()) return matchedProducts.slice(0, 20)
  if (taskSearchProductId.value) {
    const exactProduct = matchedProducts.find((item) => item.id === taskSearchProductId.value)
    return exactProduct ? [exactProduct] : []
  }
  const selected = matchedProducts.find((item) => item.id === selectedProductId.value)
  return selected
    ? [selected, ...matchedProducts.filter((item) => item.id !== selected.id)].slice(0, 20)
    : matchedProducts.slice(0, 20)
})

const copyCandidates = computed(() => historySearchResults.value ?? options.value?.history_boms ?? [])

const historyBomLabels = computed(() => {
  const choices = copyCandidates.value.map(bom => {
    const quantity = `${number(bom.order_quantity)} ${bom.product_unit_name}`.trim()
    const description = [bom.production_task_number, bom.product_name_snapshot, bom.product_color_snapshot, quantity]
      .filter(Boolean).join(' · ')
    return { bom, description }
  })
  return new Map(choices.map(choice => {
    const { bom, description } = choice
    const repeated = choices.some(other => other !== choice && other.description === description && other.bom.status === bom.status)
    const label = [description, repeated ? `V${bom.version_number}` : '', bom.status_display].filter(Boolean).join(' · ')
    return [bom.id, label]
  }))
})

const sourceReady = computed(() => {
  if (creationMethod.value === 'COPY') return Boolean(selectedHistoryBom.value)
  return Boolean(selectedProduct.value)
})

const canSubmit = computed(() => {
  if (!selectedProduct.value || !sourceReady.value || submitting.value) return false
  return !quantityRequiresReason.value || Boolean(quantityDifferenceReason.value.trim())
})

const reviewSource = computed(() => (
  creationMethod.value === 'COPY'
    ? selectedHistoryBom.value?.bom ?? null
    : null
))

const reviewQuantities = computed(() => {
  const baseline = Number(selectedProduct.value?.order_quantity || 0)
  const current = Number(selectedProduct.value?.order_quantity || 0)
  const sourceValue = reviewSource.value?.order_quantity
  const batchValue = selectedProduct.value?.batch_quantity ?? null
  return [
    { label: '订单依据数量', value: baseline, difference: 0 },
    { label: '当前任务数量', value: current, difference: current - baseline },
    { label: creationMethod.value === 'COPY' ? '历史BOM数量（参考）' : '来源数据数量', value: sourceValue == null ? null : Number(sourceValue), difference: sourceValue == null ? null : Number(sourceValue) - baseline, referenceOnly: creationMethod.value === 'COPY' },
    { label: '生产批次数量', value: batchValue === null || batchValue === undefined ? null : Number(batchValue), difference: batchValue === null || batchValue === undefined ? null : Number(batchValue) - baseline },
  ]
})

const quantityRequiresReason = computed(() => reviewQuantities.value.some((item) => !item.referenceOnly && item.difference !== null && item.difference !== 0))

const quantityCheckMessage = computed(() => {
  if (!sourceReady.value) return '选择数据来源后核对数量。'
  if (quantityRequiresReason.value) {
    const step = currentStep.value === 3 ? '本页' : '下一步'
    return `请在${step}的「数量差异说明」填写本次使用哪个数量及原因。`
  }
  if (reviewSource.value && selectedProduct.value) {
    const current = selectedProduct.value
    const unit = productEntryUnitName(current) || 'PCS'
    return `历史 BOM 为 ${number(reviewSource.value.order_quantity)} ${reviewSource.value.product_unit_name || unit}，本次按 ${number(current.order_quantity)} ${unit}创建草稿。`
  }
  return '各数量来源与当前任务数量一致。'
})

const expectedResult = computed(() => {
  if (creationMethod.value === 'COPY') {
    const source = reviewSource.value
    return source ? `${source.section_count} 个用料分类 · ${source.line_count} 行明细` : '选择历史 BOM 后显示预计结果'
  }
  return '建立 BOM 主记录和默认分区，暂不生成用料明细'
})

function apiError(error: unknown) {
  if (!(error instanceof AxiosError)) return error instanceof Error ? error.message : '请求失败，请稍后重试。'
  if (error.code === 'ECONNABORTED') return '请求超时，请稍后重试。'
  if (!error.response) return '网络连接异常，请检查后端服务。'
  const data = error.response.data as { error?: { message?: string }; detail?: string }
  return data.error?.message || data.detail || '操作失败，请检查填写内容。'
}

async function searchHistoryBoms(keyword: string) {
  const query = keyword.trim()
  const requestId = ++historySearchRequestId
  historyHasMoreResults.value = false
  historySearchResults.value = query ? [] : null
  historySearchLoading.value = Boolean(query)
  if (!query) return

  try {
    const result = await fetchBoms({ q: query, page_size: 100 })
    if (requestId !== historySearchRequestId) return
    historySearchResults.value = result.data
    historyHasMoreResults.value = result.meta.total > result.data.length
  } catch (error) {
    if (requestId === historySearchRequestId) ElMessage.error(apiError(error))
  } finally {
    if (requestId === historySearchRequestId) historySearchLoading.value = false
  }
}

function selectHistoryBom(id: string) {
  const bom = copyCandidates.value.find(item => item.id === id)
  selectedHistoryBom.value = bom ? { bom, label: historyBomLabels.value.get(bom.id) ?? bom.bom_number } : null
}

function number(value: string | number | null | undefined) {
  if (value === null || value === undefined || value === '') return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed)
    ? new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 4 }).format(parsed)
    : String(value)
}

async function loadOptions() {
  optionsLoading.value = true
  try {
    options.value = await fetchBomOptions()
    const requestedProductId = String(route.query.production_task_product_id || '')
    if (requestedProductId) {
      const requestedProduct = options.value.production_task_products.find((item) => item.id === requestedProductId)
      if (requestedProduct) {
        selectProduct(requestedProduct)
        currentStep.value = 2
      }
    }
  } catch (error) {
    ElMessage.error(apiError(error))
  } finally {
    optionsLoading.value = false
  }
}

function selectProduct(item: BomProductionTaskProduct) {
  selectedTaskProductSnapshot.value = item
  if (selectedProductId.value !== item.id) selectedProductId.value = item.id
}

function selectProductAndContinue(item: BomProductionTaskProduct) {
  selectProduct(item)
  currentStep.value = 2
}

function taskStatusTagClass(status: string) {
  if (status === 'READY' || status === 'IN_PRODUCTION' || status === 'COMPLETED') return 'is-success'
  if (status === 'PENDING_VALIDATION' || status === 'PAUSED') return 'is-warning'
  if (status === 'CANCELLED') return 'is-danger'
  return 'is-neutral'
}

function goNext() {
  if (currentStep.value === 1) {
    if (!selectedProduct.value) {
      ElMessage.warning('请先选择生产任务单及产品。')
      return
    }
    currentStep.value = 2
    return
  }
  if (!sourceReady.value) {
    ElMessage.warning('请先完成 BOM 建立方式与数据来源。')
    return
  }
  currentStep.value = 3
}

function goPrevious() {
  if (currentStep.value > 1) currentStep.value = (currentStep.value - 1) as 1 | 2
}

function differenceText(value: number | null) {
  if (value === null) return '—'
  if (value === 0) return '一致'
  return `${value > 0 ? '多' : '少'} ${number(Math.abs(value))}`
}

function taskOptionLabel(item: BomProductionTaskProduct) {
  const color = item.color_name || item.product_selection_snapshot?.color_name
  const quantity = `${number(item.order_quantity)} ${productEntryUnitName(item)}`.trim()
  return [item.task_number, item.product_name, color, quantity, item.task_status_display]
    .filter(Boolean).join(' · ')
}

let taskSearchTimer: ReturnType<typeof setTimeout> | null = null
let taskSearchRequestId = 0

function cancelPendingTaskSearch() {
  if (taskSearchTimer) clearTimeout(taskSearchTimer)
  taskSearchTimer = null
  taskSearchRequestId += 1
  taskSearchLoading.value = false
}

function filterTaskOptions(keyword: string) {
  taskSearchKeyword.value = keyword
  cancelPendingTaskSearch()
  const normalizedKeyword = keyword.trim()
  if (!normalizedKeyword) {
    remoteTaskProducts.value = []
    return
  }
  const requestId = taskSearchRequestId
  taskSearchLoading.value = true
  taskSearchTimer = setTimeout(async () => {
    try {
      const result = await fetchBomOptions(normalizedKeyword)
      if (requestId === taskSearchRequestId) remoteTaskProducts.value = result.production_task_products
    } catch (error) {
      if (requestId === taskSearchRequestId) ElMessage.error(apiError(error))
    } finally {
      if (requestId === taskSearchRequestId) taskSearchLoading.value = false
    }
  }, 250)
}

function selectTaskFromSearch(productId: string) {
  cancelPendingTaskSearch()
  taskSearchKeyword.value = ''
  const product = allTaskProducts.value.find((item) => item.id === productId)
  if (product) selectProduct(product)
}

function clearTaskSearch() {
  cancelPendingTaskSearch()
  taskSearchProductId.value = ''
  taskSearchKeyword.value = ''
  remoteTaskProducts.value = []
}

async function submit() {
  if (!canSubmit.value || !selectedProduct.value) {
    ElMessage.warning('请先完成必填信息和校验。')
    return
  }
  submitting.value = true
  try {
    const result = await createBom({
      productionTaskProductId: selectedProduct.value.id,
      creationMethod: creationMethod.value,
      sourceBomId: reviewSource.value?.id,
      taskEtag: selectedProduct.value.task_etag,
      quantityDifferenceReason: quantityDifferenceReason.value,
    })
    ElMessage.success(`${result.bom_number} 创建成功。`)
    await router.push({ name: 'bom-edit', params: { bomId: result.id } })
  } catch (error) {
    ElMessage.error(apiError(error))
  } finally {
    submitting.value = false
  }
}

function cancel() {
  void router.push({ name: 'boms' })
}

watch(selectedProductId, () => {
  selectedHistoryBom.value = null
  quantityDifferenceReason.value = ''
})

watch(creationMethod, () => {
  if (creationMethod.value !== 'COPY') {
    selectedHistoryBom.value = null
    void searchHistoryBoms('')
  }
  quantityDifferenceReason.value = ''
})

onMounted(() => { void loadOptions() })
onBeforeUnmount(() => {
  cancelPendingTaskSearch()
  historySearchRequestId += 1
})
</script>

<template>
  <section class="bom-create-page erp-glass-form" aria-label="新建 BOM">
    <header class="page-heading">
      <div>
        <h1>新建BOM</h1>
        <p>支持空白建立或复制历史BOM</p>
      </div>
    </header>

    <div class="wizard-layout">
      <nav class="wizard-steps" aria-label="BOM 建立步骤">
        <button v-for="step in wizardSteps" :key="step" type="button" class="wizard-step" :class="{ 'is-active': currentStep === step, 'is-complete': currentStep > step }" :disabled="step > currentStep || submitting" @click="currentStep = step">
          <i>{{ currentStep > step ? '✓' : step }}</i>
          <b>{{ step }}</b>
          <span>
            <strong>{{ step === 1 ? '选择任务与产品' : step === 2 ? '选择建立方式' : '检查并创建' }}</strong>
            <small>{{ step === 1 ? (selectedProduct ? '已选择生产任务单和生产产品' : '选择生产任务单及产品') : step === 2 ? '选择空白建立或复制历史BOM' : '核对数据并创建BOM草稿' }}</small>
          </span>
        </button>
      </nav>

      <main class="wizard-content" :class="{ 'has-aside': currentStep > 1 }">
        <section v-if="currentStep === 1" class="content-card task-selection" v-loading="optionsLoading">
          <h2>选择生产任务单及产品</h2>
          <ElSelect
            v-model="taskSearchProductId"
            class="task-search"
            clearable
            filterable
            :loading="taskSearchLoading"
            :filter-method="filterTaskOptions"
            placeholder="搜索生产任务单号 / 产品"
            @change="selectTaskFromSearch"
            @clear="clearTaskSearch"
          >
            <ElOption v-for="item in taskSearchOptions" :key="item.id" :label="taskOptionLabel(item)" :value="item.id" />
          </ElSelect>
          <ElTable :data="filteredProducts" border class="task-table" empty-text="没有可建立 BOM 的生产任务单">
            <ElTableColumn prop="task_number" label="生产任务单" min-width="150" show-overflow-tooltip />
            <ElTableColumn prop="customer_name" label="客户" min-width="130" show-overflow-tooltip><template #default="{ row }">{{ row.customer_name || '—' }}</template></ElTableColumn>
            <ElTableColumn label="产品" min-width="210" show-overflow-tooltip><template #default="{ row }">{{ row.product_code || row.product_number }} · {{ row.product_name }}</template></ElTableColumn>
            <ElTableColumn label="生产数量" width="110" align="right"><template #default="{ row }">{{ number(row.order_quantity) }} {{ productEntryUnitName(row) || 'PCS' }}</template></ElTableColumn>
            <ElTableColumn label="PMC状态" width="100" align="center"><template #default="{ row }"><span class="strong-tag" :class="taskStatusTagClass(row.task_status)">{{ row.task_status === 'READY' ? '已接单' : row.task_status_display }}</span></template></ElTableColumn>
            <ElTableColumn label="操作" width="84" align="center" class-name="task-action-column"><template #default="{ row }"><button type="button" class="task-select-action" @click="selectProductAndContinue(row)">选择</button></template></ElTableColumn>
          </ElTable>
          <div class="step-one-actions"><ElButton @click="cancel">返回列表</ElButton></div>
        </section>

        <section v-else-if="currentStep === 2" class="content-card method-content">
          <h2>选择建立方式</h2>
          <p class="section-note">请选择一种方式建立BOM</p>
          <div class="method-list">
            <button v-for="item in methodCards" :key="item.value" type="button" class="method-card" :class="{ 'is-selected': creationMethod === item.value }" @click="creationMethod = item.value">
              <span class="radio-dot" /><i>{{ item.value === 'COPY' ? '▦' : 'T' }}</i><span><strong>{{ item.title }}</strong><small>{{ item.description }}</small></span>
            </button>
          </div>
          <section class="source-section">
            <h3>{{ creationMethod === 'COPY' ? '选择历史BOM' : '空白BOM说明' }}</h3>
            <div v-if="creationMethod === 'COPY'" class="alternative-source">
              <ElSelect
                :model-value="selectedHistoryBom?.bom.id || ''"
                filterable remote clearable
                placeholder="输入生产任务单号或 BOM 编号搜索"
                no-data-text="没有找到可复制的历史 BOM"
                :loading="historySearchLoading"
                :remote-method="searchHistoryBoms"
                @change="selectHistoryBom"
                @clear="searchHistoryBoms('')"
              >
                <template #label>{{ selectedHistoryBom?.label }}</template>
                <ElOption v-for="item in copyCandidates" :key="item.id" :label="historyBomLabels.get(item.id)" :value="item.id" />
              </ElSelect>
              <span v-if="historyHasMoreResults">可输入更完整的生产任务单号或 BOM 编号缩小范围</span>
            </div>
            <div v-else class="blank-source">先建立BOM主记录和默认分区，创建后在编辑页新增物料。</div>
          </section>
        </section>

        <section v-else class="content-card review-content">
          <h2>检查并创建BOM草稿</h2>
          <dl class="review-meta">
            <div><dt>建立方式</dt><dd>{{ creationMethod === 'COPY' ? `复制历史BOM · ${selectedHistoryBom?.label || '—'}` : '空白建立' }}</dd></div>
            <div><dt>预计结果</dt><dd>{{ expectedResult }}</dd></div>
            <div><dt>来源产品</dt><dd>{{ selectedProduct?.product_code || selectedProduct?.product_number }} {{ selectedProduct?.product_name }}</dd></div>
          </dl>
          <table class="quantity-table"><thead><tr><th>数量来源</th><th>数量/{{ productEntryUnitName(selectedProduct) || 'PCS' }}</th><th>与本次产品数量相比</th></tr></thead><tbody><tr v-for="item in reviewQuantities" :key="item.label"><td>{{ item.label }}</td><td>{{ item.value === null ? '—' : number(item.value) }}</td><td :class="{ warning: item.difference && !item.referenceOnly }">{{ differenceText(item.difference) }}</td></tr></tbody></table>
          <label class="reason-field"><span>数量差异说明<span v-if="quantityRequiresReason"> *</span></span><ElInput v-model="quantityDifferenceReason" maxlength="500" show-word-limit :placeholder="quantityRequiresReason ? '请说明数量差异及本次执行依据' : '可选填'" /></label>
          <div class="info-strip">此操作只创建草稿，BOM需在编辑页单独确认。</div>
        </section>

        <aside v-if="currentStep > 1" class="source-aside">
          <h2>来源信息</h2><p>已从生产任务单带出以下信息，不可修改</p>
          <dl class="source-list">
            <div><dt>生产任务单</dt><dd>{{ selectedProduct?.task_number || '—' }}</dd></div>
            <div><dt>客户订单</dt><dd>{{ selectedProduct?.order_number || '—' }}</dd></div>
            <div><dt>客户名称</dt><dd>{{ selectedProduct?.customer_name || '—' }}</dd></div>
            <div><dt>产品编号</dt><dd>{{ selectedProduct?.product_code || selectedProduct?.product_number || '—' }}</dd></div>
            <div><dt>产品名称</dt><dd>{{ selectedProduct?.product_name || '—' }}</dd></div>
            <div><dt>生产数量</dt><dd>{{ number(selectedProduct?.order_quantity) }} {{ productEntryUnitName(selectedProduct) || 'PCS' }}</dd></div>
            <div><dt>任务状态</dt><dd><span class="strong-tag" :class="taskStatusTagClass(selectedProduct?.task_status || '')">{{ selectedProduct?.task_status === 'READY' ? '已接单' : selectedProduct?.task_status_display || '—' }}</span></dd></div>
            <div><dt>计划开工</dt><dd>{{ selectedProduct?.planned_start_date || '—' }}</dd></div>
            <div><dt>计划完工</dt><dd>{{ selectedProduct?.planned_end_date || selectedProduct?.delivery_date || '—' }}</dd></div>
          </dl>
          <div class="aside-divider" />
          <h2>数据校验</h2><p>请核对生产任务、建立方式和数量</p>
          <div class="check-item is-ok"><i>✓</i><span><strong>来源任务单匹配</strong><small>BOM数据与生产任务单产品一致</small></span></div>
          <div class="check-item" :class="{ 'is-ok': sourceReady }"><i>{{ sourceReady ? '✓' : '!' }}</i><span><strong>建立方式</strong><small>{{ expectedResult }}</small></span></div>
          <div class="check-item" :class="{ 'is-ok': sourceReady && !quantityRequiresReason }"><i>{{ !sourceReady ? '…' : quantityRequiresReason ? '!' : '✓' }}</i><span><strong>数量校验</strong><small>{{ quantityCheckMessage }}</small></span></div>
        </aside>
      </main>
    </div>

    <footer v-if="currentStep > 1" class="wizard-actions">
      <ElButton :disabled="submitting" @click="goPrevious">上一步</ElButton>
      <ElButton v-if="currentStep === 2" type="primary" :disabled="!sourceReady" @click="goNext">下一步：检查并创建</ElButton>
      <ElButton v-else type="primary" :loading="submitting" :disabled="!canSubmit" @click="submit">创建BOM草稿</ElButton>
    </footer>
  </section>
</template>

<style scoped lang="scss">
@use '@/styles/theme/detail' as detail;
.bom-create-page { min-width: 1320px; min-height: 1024px; padding: 0; box-sizing: border-box; background: var(--erp-page-background); color: var(--erp-color-text-primary); }
.page-heading { height: 126px; display: flex; align-items: flex-start; justify-content: space-between; box-sizing: border-box; padding-top: 18px; }
.breadcrumb { color: var(--erp-color-text-secondary); font-size: 12px; line-height: 14px; }
.page-heading h1 { margin: 5px 0 0; font-size: 28px; line-height: 34px; }
.page-heading p { margin: 3px 0 0; color: var(--erp-color-text-secondary); font-size: 14px; line-height: 17px; }
.page-heading__actions { display: flex; gap: 8px; padding-top: 26px; }
.step-card { height: 78px; display: grid; grid-template-columns: 1fr 152px 1fr 152px 1fr; align-items: center; padding: 0 60px; box-sizing: border-box; border: 1px solid var(--erp-color-border); border-radius: 10px; background: var(--erp-color-surface); }
.step { display: flex; align-items: center; gap: 14px; color: var(--erp-color-text-secondary); }
.step > span { width: 40px; height: 40px; display: grid; place-items: center; flex: none; border-radius: 50%; color: var(--erp-color-text-secondary); background: var(--erp-color-subtle); font-size: 15px; font-weight: 700; }
.step div { display: flex; flex-direction: column; gap: 6px; }
.step strong { font-size: 15px; font-weight: 500; }
.step small { color: var(--erp-color-text-secondary); font-size: 12px; }
.step.is-complete > span { color: var(--erp-color-success); background: var(--erp-color-success-soft); }
.step.is-complete strong, .step.is-current strong { color: var(--erp-color-text-primary); }
.step.is-current > span { color: var(--erp-color-brand); background: var(--erp-color-selected); }
.step-card > i { height: 2px; background: var(--erp-color-border); }
.step-card > i.is-complete { background: var(--erp-color-success); }
.content-grid { display: grid; grid-template-columns: minmax(0, 1064px) 536px; gap: 16px; margin-top: 16px; align-items: start; }
.main-column, .side-column { display: flex; flex-direction: column; gap: 16px; }
.panel, .side-card { position: relative; box-sizing: border-box; border: 1px solid var(--erp-color-border); border-radius: 10px; background: var(--erp-color-surface); }
.panel h2, .side-card h2 { margin: 0; font-size: 16px; line-height: 19px; }
.panel-description { margin: 11px 0 0; color: var(--erp-color-text-secondary); font-size: 12px; line-height: 14px; }
.task-panel { height: 238px; padding: 17px 19px; }
.task-filters { width: 600px; display: grid; grid-template-columns: 420px 168px; gap: 12px; margin-top: 16px; }
.task-card-grid { display: grid; grid-template-columns: 498px 514px; gap: 12px; margin-top: 22px; }
.task-card { position: relative; height: 84px; padding: 12px 16px; box-sizing: border-box; border: 1px solid var(--erp-color-border); border-radius: 8px; color: inherit; background: var(--erp-color-surface); font-family: inherit; text-align: left; cursor: pointer; }
.task-card.is-selected { border-color: var(--erp-color-focus); background: var(--erp-color-selected); }
.task-card__check { position: absolute; left: 16px; top: 28px; width: 28px; height: 28px; display: grid; place-items: center; border-radius: 50%; color: var(--erp-color-text-inverse); background: var(--erp-color-brand); font-size: 14px; }
.task-card__main { position: absolute; left: 16px; top: 12px; display: flex; flex-direction: column; gap: 9px; }
.task-card.is-selected .task-card__main { left: 56px; }
.task-card__main strong { font-size: 14px; line-height: 18px; }
.task-card__main small { color: var(--erp-color-text-secondary); font-size: 12px; line-height: 14px; }
.task-card__status { position: absolute; right: 18px; top: 12px; display: flex; align-items: flex-end; flex-direction: column; gap: 7px; }
.task-card__status b { min-width: 76px; height: 28px; display: grid; place-items: center; border-radius: 6px; color: var(--erp-tag-success-text); background: var(--erp-tag-success-background); font-size: 12px; font-weight: 500; }
.task-card.is-selected .task-card__status b { color: var(--erp-tag-info-text); background: var(--erp-tag-info-background); }
.task-card__status small { color: var(--erp-color-text-secondary); font-size: 11px; }
.task-empty { margin-top: 22px; color: var(--erp-color-text-muted); font-size: 13px; text-align: center; }
.product-panel { height: 164px; padding: 17px 19px; }
.product-panel__tools { position: absolute; right: 19px; top: 13px; display: flex; align-items: center; gap: 10px; }
.maintenance-source-badge { height: 28px; display: inline-flex; align-items: center; padding: 0 12px; border: 1px solid var(--erp-tag-info-border); border-radius: 6px; color: var(--erp-tag-info-text); background: var(--erp-tag-info-background); font-size: 12px; }
.change-product-button :deep(.el-button) { height: 28px; padding: 0 4px; }
.product-fields { display: grid; grid-template-columns: 150px 160px 150px 186px 130px 188px; gap: 12px; margin-top: 15px; }
.product-fields label { min-width: 0; }
.product-fields label > span { display: block; margin-bottom: 8px; color: var(--erp-color-text-secondary); font-size: 11px; }
.product-fields label > strong { height: 42px; display: flex; align-items: center; padding: 0 12px; box-sizing: border-box; overflow: hidden; border: 1px solid var(--erp-color-focus); border-radius: 6px; background: var(--erp-color-readonly); font-size: 13px; font-weight: 500; text-overflow: ellipsis; white-space: nowrap; }
.product-empty { margin-top: 28px; color: var(--erp-color-text-muted); font-size: 13px; text-align: center; }
.method-panel { height: 318px; padding: 17px 19px; }
.method-card { position: relative; height: 82px; padding: 11px 16px; box-sizing: border-box; border: 1px solid var(--erp-color-border); border-radius: 8px; color: inherit; background: var(--erp-color-surface); font-family: inherit; text-align: left; cursor: pointer; }
.method-card.is-selected { border-color: var(--erp-color-brand); background: var(--erp-color-selected); }
.method-card > span:nth-child(2) { position: absolute; left: 46px; top: 11px; display: flex; flex-direction: column; gap: 8px; }
.method-card strong { font-size: 14px; line-height: 17px; }
.method-card small { width: 254px; color: var(--erp-color-text-secondary); font-size: 12px; line-height: 18px; }
.method-card > b { position: absolute; right: 16px; top: 9px; width: 48px; height: 26px; display: grid; place-items: center; border-radius: 6px; color: var(--erp-color-brand); background: var(--erp-color-surface); font-size: 12px; font-weight: 500; }
.radio-dot { position: absolute; left: 16px; top: 17px; width: 18px; height: 18px; box-sizing: border-box; border: 1px solid var(--erp-color-border-strong); border-radius: 50%; }
.method-card.is-selected .radio-dot { border: 5px solid var(--erp-color-brand); background: var(--erp-color-surface); }
.alternative-source-card { position: absolute; left: 19px; right: 19px; top: 175px; height: 122px; }
.alternative-source-card { position: relative; height: 122px; padding: 13px 15px; box-sizing: border-box; border: 1px solid var(--erp-color-border); border-radius: 8px; background: var(--erp-color-subtle); text-align: left; }
.alternative-source-card > span { display: block; color: var(--erp-color-text-secondary); font-size: 12px; }
.alternative-source-card { display: flex; align-items: center; gap: 16px; }
.alternative-source-card .el-select { width: 560px; }
.alternative-source-card p { margin: 0; color: var(--erp-color-warning); font-size: 12px; }
.blank-source-card { flex-direction: column; justify-content: center; align-items: flex-start; }
.blank-source-card strong { font-size: 14px; }
.side-card { width: 536px; padding: 17px 19px; }
.check-card { height: 260px; }
.check-card header { display: flex; align-items: center; justify-content: space-between; }
.check-card header > span { min-width: 112px; height: 26px; display: grid; place-items: center; border-radius: 6px; font-size: 12px; }
.check-card header .is-warning { color: var(--erp-tag-warning-text); background: var(--erp-tag-warning-background); }
.check-card header .is-success { color: var(--erp-tag-success-text); background: var(--erp-tag-success-background); }
.check-row { position: relative; height: 50px; display: grid; grid-template-columns: 22px 1fr 86px; gap: 12px; align-items: center; }
.check-row:first-of-type { margin-top: 10px; }
.check-row > i { width: 22px; height: 22px; display: grid; place-items: center; border-radius: 50%; color: var(--erp-color-warning); background: var(--erp-color-warning-soft); font-size: 12px; font-style: normal; font-weight: 700; }
.check-row.is-ready > i { color: var(--erp-color-success); background: var(--erp-color-success-soft); }
.check-row > div { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.check-row strong { font-size: 13px; font-weight: 500; }
.check-row small { overflow: hidden; color: var(--erp-color-text-secondary); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.check-row > b { height: 26px; display: grid; place-items: center; border-radius: 6px; color: var(--erp-tag-warning-text); background: var(--erp-tag-warning-background); font-size: 12px; font-weight: 500; }
.check-row.is-ready > b { color: var(--erp-tag-success-text); background: var(--erp-tag-success-background); }
.maintenance-card { height: 198px; }
.maintenance-card > p, .result-card > p { margin: 11px 0 0; color: var(--erp-color-text-secondary); font-size: 12px; }
.maintenance-tags { display: flex; flex-wrap: wrap; gap: 10px 8px; margin-top: 18px; }
.maintenance-tags span { min-height: 26px; display: grid; place-items: center; padding: 0 13px; border-radius: 6px; color: var(--erp-tag-info-text); background: var(--erp-tag-info-background); font-size: 12px; }
.maintenance-note { height: 24px; display: flex; align-items: center; margin-top: 14px; padding: 0 12px; border-radius: 5px; color: var(--erp-color-brand); background: var(--erp-color-selected); font-size: 11px; }
.result-card { height: 262px; }
.result-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-top: 17px; }
.result-fields label > span { display: block; margin-bottom: 8px; color: var(--erp-color-text-secondary); font-size: 11px; }
.result-fields label > strong { height: 42px; display: flex; align-items: center; padding: 0 12px; box-sizing: border-box; border: 1px solid var(--erp-color-border); border-radius: 6px; background: var(--erp-color-subtle); font-size: 13px; font-weight: 500; }
.result-actions { position: absolute; right: 19px; bottom: 15px; display: flex; gap: 8px; }
.result-actions .el-button:last-child { width: 168px; }
:deep(.el-input__wrapper), :deep(.el-select__wrapper), :deep(.el-button) { min-height: 32px; }

/* 230px 侧栏 + 64px 页面留白 + 1064px 主栏 + 16px 间距 + 536px 检查栏，
   低于 1920px 时双栏已无法完整容纳，改为上下排列，避免固定宽度子项侵入右栏。 */
@media (max-width: 1919px) and (min-width: 769px) {
  .bom-create-page { min-width: 0; }
  .content-grid { grid-template-columns: minmax(0, 1fr); }
  .side-card { width: 100%; }
}

/* BOM-V3-02：以 1920×1080 原型为基准的三步建立流程。 */
.bom-create-page { min-width: 0; min-height: 0; padding: 0; background: transparent; color: var(--erp-color-text-primary); }
.page-heading { height: 107px; padding: 15px 0 0; }
.page-heading h1 { margin: 0; font-family: "Noto Serif SC", "Songti SC", serif; font-size: 34px; line-height: 44px; letter-spacing: -.5px; }
.page-heading p { margin: 8px 0 0; color: var(--erp-color-text-primary); font-size: 15px; line-height: 23px; }
.wizard-layout { display: grid; grid-template-columns: 212px minmax(0, 1fr); gap: 14px; }
.wizard-steps { min-height: 0; padding-top: 18px; }
.wizard-step { position: relative; width: 100%; min-height: 153px; display: grid; grid-template-columns: 38px 22px 1fr; align-items: start; gap: 9px; padding: 0; border: 0; color: var(--erp-color-text-primary); background: transparent; font-family: inherit; text-align: left; }
.wizard-step:not(:last-child)::after { content: ""; position: absolute; left: 18px; top: 38px; width: 1px; height: 108px; background: var(--erp-color-border); }
.wizard-step > i { width: 38px; height: 38px; display: grid; place-items: center; z-index: 1; box-sizing: border-box; border: 1px solid var(--erp-color-border); border-radius: 50%; background: var(--erp-color-surface); color: var(--erp-color-text-primary); font-size: 14px; font-style: normal; }
.wizard-step > b { padding-top: 8px; color: var(--erp-color-text-primary); font-size: 14px; font-weight: 500; }
.wizard-step > span { display: flex; flex-direction: column; gap: 9px; padding-top: 7px; }
.wizard-step strong { font-size: 16px; line-height: 25px; font-weight: 500; }
.wizard-step small { color: var(--erp-color-text-secondary); font-size: 13px; line-height: 21px; }
.wizard-step.is-active > i { border-color: var(--erp-color-brand); color: var(--erp-color-text-inverse); background: var(--erp-color-brand); }
.wizard-step.is-active > b { color: var(--erp-color-brand); }
.wizard-step.is-complete > i { border-color: var(--erp-color-success-border); color: var(--erp-color-success); }
.wizard-step.is-complete > b { color: var(--erp-color-success); }
.wizard-step:disabled { cursor: default; opacity: 1; }
.wizard-content { min-width: 0; }
.wizard-content.has-aside { display: grid; grid-template-columns: minmax(0, 1fr) 433px; gap: 14px; }
.content-card, .source-aside { @include detail.surface; height: auto; min-height: 0; overflow: visible; }
.content-card { padding: 18px 20px 20px; }
.content-card h2, .source-aside h2 { margin: 0; font-family: "Noto Serif SC", "Songti SC", serif; font-size: 21px; line-height: 32px; }
.section-note, .source-aside > p { margin: 0; color: var(--erp-color-text-secondary); font-size: 13px; line-height: 22px; }
.task-selection { position: relative; }
.task-search { width: 620px; margin-top: 20px; }
.task-table { margin-top: 12px; --el-table-header-bg-color: var(--erp-table-header-background); --el-table-row-hover-bg-color: var(--erp-table-hover); --el-table-border-color: var(--erp-table-border); }
.task-table :deep(th.el-table__cell) { height: 40px; color: var(--erp-table-header-text); font-size: 13px; font-weight: 500; }
.task-table :deep(td.el-table__cell) { height: 54px; color: var(--erp-table-text); font-size: 13px; }
.task-table :deep(td.task-action-column .cell) { padding-left: 8px !important; padding-right: 8px !important; }
.strong-tag { min-width: 56px; height: 24px; display: inline-flex; align-items: center; justify-content: center; padding: 0 8px; box-sizing: border-box; border: 0; border-radius: 999px; color: var(--erp-tag-success-text); background: var(--erp-tag-success-background); font-family: "Noto Sans SC", sans-serif; font-size: 12px; line-height: 18px; font-weight: 500; white-space: nowrap; }
.strong-tag.is-success { background: var(--erp-tag-success-background); }
.strong-tag.is-warning { background: var(--erp-tag-warning-background); }
.strong-tag.is-danger { background: var(--erp-tag-danger-background); }
.strong-tag.is-neutral { background: var(--erp-tag-neutral-background); }
.task-select-action { min-width: 56px; height: 32px; padding: 0 8px; border: 0; border-radius: 5px; color: var(--erp-color-brand); background: transparent; font-family: inherit; font-size: 13px; font-weight: 500; cursor: pointer; }
.task-select-action:hover, .task-select-action:focus-visible { color: var(--erp-color-brand-hover); background: var(--erp-color-selected); outline: none; }
.info-strip { min-height: 42px; display: flex; align-items: center; margin-top: 14px; padding: 9px 14px; box-sizing: border-box; border-radius: 4px; color: var(--erp-color-info); background: var(--erp-color-info-soft); font-size: 13px; line-height: 22px; }
.step-one-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 14px; }
.step-one-actions .el-button { min-width: 116px; height: 36px; border-radius: 5px; color: var(--erp-button-secondary-text); background: var(--erp-button-secondary-background); border-color: var(--erp-button-secondary-border); }
.method-content { padding-top: 16px; }
.method-list { display: flex; flex-direction: column; gap: 8px; margin-top: 12px; }
.method-card { position: relative; width: 100%; height: 76px; display: grid; grid-template-columns: 18px 28px 1fr; align-items: center; gap: 15px; padding: 0 18px; @include detail.inset; color: var(--erp-color-text-primary); font-family: inherit; text-align: left; cursor: pointer; }
.method-card.is-selected { border-color: var(--erp-color-focus); background: var(--erp-color-selected); }
.method-card .radio-dot { position: static; width: 14px; height: 14px; border: 1px solid var(--erp-color-border-strong); border-radius: 50%; }
.method-card.is-selected .radio-dot { border: 4px solid var(--erp-color-brand); }
.method-card > i { width: 26px; height: 30px; display: grid; place-items: center; border: 1px solid var(--erp-color-border-strong); border-radius: 2px; color: var(--erp-color-text-secondary); font-size: 13px; font-style: normal; }
.method-card > span:last-child { display: flex; flex-direction: column; gap: 6px; }
.method-card strong { font-size: 15px; line-height: 22px; font-weight: 500; }
.method-card small { color: var(--erp-color-text-secondary); font-size: 12px; line-height: 19px; }
.source-section { margin-top: 18px; }
.source-section h3 { margin: 0; font-size: 18px; line-height: 28px; font-weight: 500; }
.alternative-source, .blank-source { @include detail.inset; margin-top: 10px; padding: 18px; }
.alternative-source { display: flex; align-items: center; gap: 14px; }
.alternative-source .el-select { width: 520px; }
.alternative-source > span, .blank-source { color: var(--erp-color-text-secondary); font-size: 13px; }
.review-content { padding-top: 16px; }
.review-meta { margin: 12px 0 14px; }
.review-meta > div { display: grid; grid-template-columns: 120px 1fr; min-height: 36px; align-items: center; }
.review-meta dt { color: var(--erp-color-text-secondary); font-size: 13px; }
.review-meta dd { margin: 0; font-size: 13px; }
.quantity-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.quantity-table th, .quantity-table td { height: 42px; padding: 0 15px; border: 1px solid var(--erp-table-border); text-align: left; }
.quantity-table th { color: var(--erp-table-header-text); background: var(--erp-table-header-background); font-weight: 500; }
.quantity-table .warning { color: var(--erp-color-warning); font-weight: 500; }
.reason-field { display: block; margin-top: 16px; }
.reason-field > span { display: block; margin-bottom: 8px; color: var(--erp-color-text-secondary); font-size: 12px; }
.reason-field > span > span { color: var(--erp-color-danger); }
.source-aside { padding: 17px 23px 20px; }
.source-list { margin: 12px 0 0; }
.source-list > div { min-height: 36px; display: grid; grid-template-columns: 148px minmax(0, 1fr); align-items: center; font-size: 14px; line-height: 22px; }
.source-list dt { color: var(--erp-color-text-secondary); }
.source-list dd { min-width: 0; margin: 0; overflow: hidden; font-weight: 500; text-overflow: ellipsis; white-space: nowrap; }
.aside-divider { height: 1px; margin: 12px 0 13px; background: var(--erp-color-border); }
.check-item { min-height: 64px; display: grid; grid-template-columns: 28px 1fr; gap: 13px; align-items: start; padding-top: 9px; }
.check-item > i { width: 28px; height: 28px; display: grid; place-items: center; border-radius: 50%; color: var(--erp-color-warning); background: var(--erp-color-warning-soft); font-size: 13px; font-style: normal; font-weight: 700; }
.check-item.is-ok > i { color: var(--erp-color-success); background: var(--erp-color-success-soft); }
.check-item > span { display: flex; flex-direction: column; gap: 3px; }
.check-item strong { font-size: 14px; line-height: 23px; font-weight: 500; }
.check-item small { color: var(--erp-color-text-secondary); font-size: 12px; line-height: 20px; }
.wizard-actions { position: relative; z-index: 3; height: 64px; display: flex; align-items: center; justify-content: flex-end; gap: 10px; margin: 14px 0 0 226px; padding: 0 18px; @include detail.surface; }
.wizard-actions .el-button:first-child { min-width: 160px; }
.wizard-actions .el-button:last-child { min-width: 240px; }
:deep(.el-button--primary:not(.is-disabled)) { --el-button-bg-color: var(--erp-button-primary-background); --el-button-border-color: var(--erp-button-primary-background); --el-button-hover-bg-color: var(--erp-button-primary-hover-background); --el-button-hover-border-color: var(--erp-button-primary-hover-background); color: var(--erp-button-primary-text); background: var(--erp-button-primary-background); border-color: var(--erp-button-primary-border); }
:deep(.el-input__wrapper), :deep(.el-select__wrapper) { height: 32px; min-height: 32px; border-radius: var(--erp-radius-control); }

@media (max-width: 1500px) {
  .wizard-layout { grid-template-columns: 190px minmax(0, 1fr); }
  .wizard-content.has-aside { grid-template-columns: minmax(0, 1fr); }
  .wizard-actions { margin: 14px 0 0 204px; }
}

@media (max-width: 900px) {
  .bom-create-page { padding: 0; }
  .wizard-layout { display: block; }
  .wizard-steps { min-height: 0; display: grid; grid-template-columns: repeat(3, 1fr); margin-bottom: 12px; padding: 0; }
  .wizard-step { min-height: 76px; grid-template-columns: 34px 1fr; }
  .wizard-step > b { display: none; }
  .wizard-step:not(:last-child)::after { left: 34px; top: 18px; width: calc(100% - 30px); height: 1px; }
  .wizard-step > span { padding-right: 8px; }
  .wizard-step small { display: none; }
  .task-search { width: 100%; }
  .wizard-actions { margin-left: 0; }
}
</style>
