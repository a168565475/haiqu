<script setup lang="ts">
import ActionSelectButton from '@/components/common/ActionSelectButton.vue'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { AxiosError } from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, Plus } from '@element-plus/icons-vue'

import { deleteBom, fetchBomForEdit, fetchBomFilterOptions, fetchBoms } from '@/api/boms'
import BomTaskPipePreviewDialog from './BomTaskPipePreviewDialog.vue'
import searchIcon from '@/assets/crm-v2/search.svg'
import { useAuthStore } from '@/stores/auth'
import { onPageReturn } from '@/composables/usePageActive'
import type { Bom, BomFilterOptions, BomQuery, BomStatus } from '@/types/bom'

const router = useRouter()
const authStore = useAuthStore()
const rows = ref<Bom[]>([])
const options = ref<BomFilterOptions | null>(null)
const loading = ref(false)
let latestRowsRequest = 0
let latestOptionsRequest = 0
const optionsError = ref('')
const optionsLoading = ref(false)
const errorMessage = ref('')
const page = ref(1)
const pageSize = ref(50)
const total = ref(0)
const deletingId = ref('')
const pipePreviewBomId = ref('')
const updatedRange = ref<[string, string] | null>(null)

const filters = reactive<{ q: string; status: BomStatus | ''; product_category_id: string; product_catalog_category_id: string }>({
  q: '',
  status: '',
  product_category_id: '',
  product_catalog_category_id: '',
})
const categoryFilterValue = computed({
  get: () => filters.product_catalog_category_id ? `catalog:${filters.product_catalog_category_id}` : filters.product_category_id,
  set: (value: string | undefined) => {
    const selected = value || ''
    filters.product_catalog_category_id = selected.startsWith('catalog:') ? selected.slice(8) : ''
    filters.product_category_id = selected.startsWith('catalog:') ? '' : selected
  },
})

const canCreate = computed(() => (
  authStore.hasPermission('boms.add_bom')
  && authStore.hasPermission('production_tasks.view_productiontask')
))
const canEdit = computed(() => authStore.hasPermission('boms.change_bom'))
const canDelete = computed(() => authStore.hasPermission('boms.delete_bom'))

function apiError(error: unknown) {
  if (!(error instanceof AxiosError)) return error instanceof Error ? error.message : '请求失败，请稍后重试。'
  if (!error.response) return '网络连接异常，请检查后端服务。'
  const data = error.response.data as { error?: { message?: string }; detail?: string }
  if (error.response.status === 403) return '当前账号没有查看 BOM 的权限。'
  return data.error?.message || data.detail || 'BOM 数据加载失败。'
}

function buildQuery(): BomQuery {
  return {
    page: page.value,
    page_size: pageSize.value,
    q: filters.q.trim() || undefined,
    status: filters.status || undefined,
    product_category_id: filters.product_category_id || undefined,
    product_catalog_category_id: filters.product_catalog_category_id || undefined,
    updated_after: updatedRange.value?.[0] || undefined,
    updated_before: updatedRange.value?.[1] || undefined,
  }
}

// 输入框可能有还没按回车的文字，返回时仍按上一次实际查询加载。
let lastQuery = buildQuery()
function loadRows() {
  return requestRows(buildQuery())
}
async function requestRows(query: BomQuery): Promise<boolean> {
  lastQuery = query
  const requestId = ++latestRowsRequest
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await fetchBoms(query)
    if (requestId !== latestRowsRequest) return true
    rows.value = result.data
    total.value = result.meta.total
    if (page.value > result.meta.total_pages && result.meta.total_pages > 0) {
      page.value = result.meta.total_pages
      return requestRows({ ...query, page: page.value })
    }
    return true
  } catch (error) {
    if (requestId !== latestRowsRequest) return true
    rows.value = []
    total.value = 0
    errorMessage.value = apiError(error)
    return false
  } finally {
    if (requestId === latestRowsRequest) loading.value = false
  }
}

async function loadFilterOptions(): Promise<boolean> {
  const requestId = ++latestOptionsRequest
  optionsLoading.value = true
  optionsError.value = ''
  try {
    const result = await fetchBomFilterOptions()
    if (requestId === latestOptionsRequest) options.value = result
    return true
  } catch (error) {
    if (requestId !== latestOptionsRequest) return true
    optionsError.value = apiError(error)
    return false
  } finally {
    if (requestId === latestOptionsRequest) optionsLoading.value = false
  }
}

function search() {
  page.value = 1
  void loadRows()
}

function handleSearchEnter(event: KeyboardEvent) {
  if (event.isComposing) return
  event.preventDefault()
  search()
}

function resetFilters() {
  filters.q = ''
  filters.status = ''
  filters.product_category_id = ''
  filters.product_catalog_category_id = ''
  updatedRange.value = null
  search()
}

function openCreate() {
  if (!canCreate.value) return
  void router.push({ name: 'bom-create' })
}

function openProductInformation() {
  void router.push({ name: 'product-catalog' })
}

function number(value: string | number | null) {
  if (value === null || value === '') return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 4 }).format(parsed) : String(value)
}

function dateTime(value: string) {
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value || '—'
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(parsed)
}

function statusType(row: Bom) {
  return row.quantity_requires_confirmation ? 'warning' : row.status === 'VERIFIED' ? 'success' : 'warning'
}

function sectionText(row: Bom) {
  return row.section_summary.length
    ? row.section_summary.map((item) => `${({ PROFILE: '型材', ACCESSORY: '配件', FABRIC: '面辅料' } as Record<string, string>)[item.type] || item.label} ${item.count}`).join(' · ')
    : '尚未添加用料明细'
}

function statusText(row: Bom) {
  return row.is_order_product_outdated
    ? '订单产品已变更'
    : row.is_order_quantity_outdated
      ? '订单数量已变更'
      : row.quantity_requires_confirmation ? '数量待确认' : row.status_display
}

function openPreview(row: Bom) {
  void router.push({ name: 'bom-preview', params: { bomId: row.id } })
}

function openEdit(row: Bom) {
  if (!canEdit.value) return
  void router.push({ name: 'bom-edit', params: { bomId: row.id } })
}

async function deleteRow(row: Bom) {
  if (!canDelete.value || deletingId.value) return
  try {
    await ElMessageBox.confirm(
      `确定永久删除“${row.bom_number}”及其明细吗？生产任务单将保留。已排产不能删除，删除后无法恢复。`,
      '确认删除 BOM',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  deletingId.value = row.id
  try {
    const current = await fetchBomForEdit(row.id)
    await deleteBom(row.id, current.etag)
    ElMessage.success('BOM 已删除。')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await loadRows()
  } catch (error) {
    ElMessage.error(apiError(error))
  } finally {
    deletingId.value = ''
  }
}

function handleRowCommand(command: string, row: Bom) {
  if (command === 'preview') openPreview(row)
  if (command === 'task-pipes') pipePreviewBomId.value = row.id
  if (command === 'edit') openEdit(row)
  if (command === 'delete') void deleteRow(row)
}

onMounted(() => { void loadRows(); void loadFilterOptions() })
onPageReturn(() => { void requestRows(lastQuery); void loadFilterOptions() })
onBeforeUnmount(() => { ++latestRowsRequest; ++latestOptionsRequest })
</script>

<template>
  <section class="bom-list-page erp-glass-list" aria-label="BOM 列表">
    <section v-glass-spotlight class="erp-list-filter">
    <header class="bom-page-heading erp-list-heading">
      <div class="bom-page-heading__title"><h1>BOM 管理</h1><span>{{ total }} 个 BOM</span></div>
    </header>

    <ElAlert v-if="optionsError" type="warning" :title="`筛选选项加载失败：${optionsError}`" :closable="false"><ElButton class="erp-button-motion" size="small" @click="loadFilterOptions">重试选项</ElButton></ElAlert>

    <section class="filter-row erp-list-filters" aria-label="BOM 快速筛选">
        <ElInput v-model="filters.q" class="search-filter" clearable placeholder="搜索 BOM / 任务 / 订单 / 产品" @keydown.enter="handleSearchEnter" @clear="search">
          <template #suffix><button type="button" class="bom-search-button erp-list-search-button" aria-label="搜索 BOM" @click="search"><img :src="searchIcon" alt="" aria-hidden="true" /></button></template>
        </ElInput>
        <ElSelect v-model="filters.status" placeholder="确认状态：全部" clearable @change="search">
          <ElOption label="待确认" value="PENDING_CONFIRMATION" />
          <ElOption label="已确认" value="VERIFIED" />
        </ElSelect>
        <ElSelect v-model="categoryFilterValue" :loading="optionsLoading" placeholder="产品类别：全部" clearable @change="search">
          <ElOptionGroup v-if="options?.product_catalog_categories?.length" label="产品管理">
            <ElOption v-for="item in options.product_catalog_categories" :key="item.id" :label="item.category_name" :value="`catalog:${item.id}`" />
          </ElOptionGroup>
          <ElOptionGroup v-if="options?.product_categories.length" label="旧产品信息">
            <ElOption v-for="item in options.product_categories" :key="item.id" :label="item.category_name" :value="item.id" />
          </ElOptionGroup>
        </ElSelect>
        <ElDatePicker
          v-model="updatedRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          aria-label="更新日期范围"
          clearable
          @change="search"
        />
        <ElPopover popper-class="erp-list-filter-popover" placement="bottom-end" :width="260" trigger="click">
          <template #reference><ElButton class="erp-button-motion" :icon="ArrowDown">更多筛选</ElButton></template>
          <div class="more-filter-panel"><span>当前页已展示全部可用筛选项。</span><ElButton text type="primary" @click="openProductInformation">产品管理</ElButton><ElButton text type="primary" @click="resetFilters">重置全部筛选</ElButton></div>
        </ElPopover>
      <div class="erp-list-filter-actions"><ElButton class="erp-button-motion" @click="resetFilters">重置</ElButton><ElButton class="erp-button-motion" type="primary" @click="search">应用筛选</ElButton></div>
    </section>

    </section>

    <section class="list-card erp-list-data" aria-label="BOM 清单">
      <div class="erp-list-toolbar">      <div v-if="canCreate" class="bom-filter-actions">
        <ElButton class="erp-button-motion" type="primary" :icon="Plus" @click="openCreate()">新建 BOM</ElButton>
      </div></div>
      <div class="erp-list-table-frame">
      <ElAlert v-if="errorMessage" type="error" :closable="false" show-icon>{{ errorMessage }}</ElAlert>
      <ElTable v-else v-loading="loading" :data="rows" height="100%" border row-key="id" empty-text="暂无 BOM，可从生产任务单新建">
        <ElTableColumn label="生产任务单号" width="120"><template #default="scope"><strong class="cell-single">{{ scope.row.production_task_number || '—' }}</strong></template></ElTableColumn>
        <ElTableColumn prop="bom_number" label="BOM 编号" width="150" />
        <ElTableColumn label="产品编码" width="160"><template #default="scope"><span class="cell-single">{{ scope.row.product_code_snapshot || scope.row.product_number_snapshot || '—' }}</span></template></ElTableColumn>
        <ElTableColumn label="产品名称" width="220"><template #default="scope"><span class="cell-single">{{ scope.row.product_name_snapshot || '—' }}</span></template></ElTableColumn>
        <ElTableColumn label="规格" width="180" show-overflow-tooltip><template #default="scope"><span class="cell-single">{{ scope.row.specification_snapshot || '—' }}</span></template></ElTableColumn>
        <ElTableColumn label="颜色" width="140"><template #default="scope"><span class="cell-single">{{ scope.row.product_color_snapshot || '—' }}</span></template></ElTableColumn>
        <ElTableColumn label="订单数量" width="120" align="right"><template #default="scope"><span class="quantity-cell"><strong>{{ number(scope.row.current_order_quantity) }}</strong><span v-if="scope.row.product_unit_name">{{ scope.row.product_unit_name }}</span></span></template></ElTableColumn>
        <ElTableColumn label="用料分区" min-width="250" show-overflow-tooltip><template #default="scope">{{ sectionText(scope.row) }}</template></ElTableColumn>
        <ElTableColumn label="确认状态" width="140" align="center"><template #default="scope"><ElTag :type="statusType(scope.row)" effect="dark">{{ statusText(scope.row) }}</ElTag></template></ElTableColumn>
        <ElTableColumn label="更新人" width="120"><template #default="scope"><span class="cell-single">{{ scope.row.updated_by_name || '—' }}</span></template></ElTableColumn>
        <ElTableColumn label="更新时间" width="170"><template #default="scope"><span class="cell-single">{{ dateTime(scope.row.updated_at) }}</span></template></ElTableColumn>
        <ElTableColumn label="操作" width="72" align="center" fixed="right" class-name="operation-column">
          <template #default="scope">
            <ElDropdown :persistent="false" trigger="click" @command="(command: string) => handleRowCommand(command, scope.row)">
              <ActionSelectButton :loading="deletingId === scope.row.id" :aria-label="`${scope.row.bom_number} 选择操作`" />
              <template #dropdown>
                <ElDropdownMenu>
                  <ElDropdownItem command="preview">预览</ElDropdownItem>
                  <ElDropdownItem command="task-pipes">整单管材预览</ElDropdownItem>
                  <ElDropdownItem command="edit" :disabled="!canEdit">编辑</ElDropdownItem>
                  <ElDropdownItem command="delete" :disabled="!canDelete" divided>删除</ElDropdownItem>
                </ElDropdownMenu>
              </template>
            </ElDropdown>
          </template>
        </ElTableColumn>
      </ElTable>
      </div>
      <footer class="list-card__footer erp-list-footer"><span>共 {{ total }} 条</span><ElPagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :pager-count="5" layout="sizes, prev, pager, next" :total="total" @current-change="loadRows" @size-change="search" /></footer>
    </section>

    <BomTaskPipePreviewDialog v-if="pipePreviewBomId" :bom-id="pipePreviewBomId" @close="pipePreviewBomId = ''" />
  </section>
</template>

<style scoped lang="scss">
.bom-page-heading__title { display: flex; align-items: center; gap: 14px; }
.bom-page-heading__title > span { color: var(--erp-color-text-secondary); font-size: 13px; }
.filter-row .search-filter { width: 250px; min-width: 250px; flex: none; }
.filter-row > :deep(.el-select) { width: 196px; flex: none; }
.filter-row > :deep(.el-date-editor) { width: 258px; flex: none; }
.cell-single { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.quantity-cell { display: inline-flex; align-items: baseline; justify-content: flex-end; gap: 4px; white-space: nowrap; }
.quantity-cell > span { color: var(--erp-table-text); font-size: 11px; }
.more-filter-panel { display: flex; flex-direction: column; gap: 8px; color: var(--erp-color-text-secondary); font-size: 12px; }
</style>
