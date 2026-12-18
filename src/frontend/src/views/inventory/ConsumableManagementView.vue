<script setup lang="ts">
import { computed, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { ArrowDown } from '@element-plus/icons-vue'
import { ElMessage, type FormInstance } from 'element-plus'

import {
  fetchConsumableMovements, fetchConsumableOptions, fetchConsumableStock, issueConsumable, receiveConsumable,
} from '@/api/consumables'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import { useAuthStore } from '@/stores/auth'
import type { ConsumableMovement, ConsumableOptionsResponse, ConsumableStock } from '@/types/consumables'
import { createClientUuid } from '@/utils/clientUuid'
import { compactDecimal } from '@/utils/compactDecimal'
import { workbenchErrorMessage } from '@/utils/workbench'

const auth = useAuthStore()
const canRegister = computed(() => auth.hasPermission('inventory.add_consumablemovement'))
const stock = ref<ConsumableStock[]>([])
const stockPage = ref(1)
const stockTotal = ref(0)
const stockLoading = ref(false)
const stockError = ref('')

const historyItem = ref<ConsumableStock>()
const historyDirection = ref<'' | 'IN' | 'OUT'>('')
const history = ref<ConsumableMovement[]>([])
const historyPage = ref(1)
const historyTotal = ref(0)
const historyLoading = ref(false)
const historyError = ref('')

const editorOpen = ref(false)
const inbound = ref(true)
const editorTitle = computed(() => inbound.value ? '耗材入库' : '耗材出库')
const editor = ref<FormInstance>()
const saving = ref(false)
const saveError = ref('')
const options = ref<ConsumableOptionsResponse>({ data: [], supplier_names: [] })
const optionsRequest = shallowRef<Promise<void>>()
const optionsError = ref('')
let clientRequestId = ''
const form = reactive({
  name: '', specification: '', unit: '', quantity: '', supplier_name: '',
  unit_price: '', consumable_id: '', recipient_name: '',
})
const namedOptions = computed(() => {
  const name = form.name.trim()
  return options.value.data.filter(item => item.name.trim() === name)
})
const historyValues = computed(() => ({
  name: distinctValues(options.value.data.map(item => item.name)),
  specification: distinctValues((form.name.trim() ? namedOptions.value : options.value.data).map(item => item.specification)),
  unit: distinctValues(options.value.data.map(item => item.unit)),
  supplier_name: distinctValues(options.value.supplier_names),
}))
const matchedOption = computed(() => namedOptions.value.find(item => item.specification.trim() === form.specification.trim()))

watch(() => form.name.trim(), (_, previousName) => {
  if (!previousName) return
  form.specification = ''
  form.unit = ''
})
watch(matchedOption, (item, previous) => {
  if (item) form.unit = item.unit.trim()
  else if (previous && form.unit === previous.unit.trim()) form.unit = ''
})

const required = { required: true, whitespace: true, message: '请填写此项' }
const dateTime = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'short', timeStyle: 'medium', hour12: false,
})

async function loadStock() {
  stockLoading.value = true
  stockError.value = ''
  try {
    const result = await fetchConsumableStock(stockPage.value)
    stock.value = result.data
    stockTotal.value = result.meta.total
    const matched = historyItem.value && stock.value.find(item => item.id === historyItem.value?.id)
    if (matched) {
      historyItem.value = matched
    } else if (!historyItem.value && stock.value.length) {
      showHistory(stock.value[0]!)
    }
  } catch (error) {
    stockError.value = workbenchErrorMessage(error, '读取耗材库存')
  } finally {
    stockLoading.value = false
  }
}

async function loadHistory(id: string) {
  const direction = historyDirection.value
  historyLoading.value = true
  historyError.value = ''
  try {
    const result = await fetchConsumableMovements(id, historyPage.value, direction || undefined)
    if (historyItem.value?.id !== id || historyDirection.value !== direction) return
    history.value = result.data
    historyTotal.value = result.meta.total
  } catch (error) {
    if (historyItem.value?.id === id && historyDirection.value === direction) {
      historyError.value = workbenchErrorMessage(error, '读取耗材收发记录')
    }
  } finally {
    if (historyItem.value?.id === id && historyDirection.value === direction) historyLoading.value = false
  }
}

function showHistory(item: ConsumableStock) {
  if (historyItem.value?.id === item.id) {
    historyItem.value = item
    void loadHistory(item.id)
    return
  }
  historyItem.value = item
  historyDirection.value = ''
  history.value = []
  historyTotal.value = 0
  historyPage.value = 1
  void loadHistory(item.id)
}

function changeHistoryDirection(direction: '' | 'IN' | 'OUT') {
  if (!historyItem.value || historyDirection.value === direction) return
  historyDirection.value = direction
  historyPage.value = 1
  void loadHistory(historyItem.value.id)
}

function distinctValues(values: string[]) {
  return [...new Set(values.map(value => value.trim()).filter(Boolean))]
}

function suggest(field: keyof typeof historyValues.value) {
  return async (query: string) => {
    await optionsRequest.value
    const keyword = query.trim().toLowerCase()
    return historyValues.value[field].filter(value => value.toLowerCase().includes(keyword)).map(value => ({ value }))
  }
}

function loadOptions() {
  if (optionsRequest.value) return
  optionsError.value = ''
  optionsRequest.value = fetchConsumableOptions()
    .then(result => { options.value = result })
    .catch(error => { optionsError.value = workbenchErrorMessage(error, '读取耗材选项') })
    .finally(() => { optionsRequest.value = undefined })
}

function openEditor(isInbound: boolean) {
  Object.assign(form, {
    name: '', specification: '', unit: '', quantity: '', supplier_name: '',
    unit_price: '', consumable_id: '', recipient_name: '',
  })
  editor.value?.clearValidate()
  inbound.value = isInbound
  clientRequestId = createClientUuid()
  saveError.value = ''
  editorOpen.value = true
  loadOptions()
}

async function save() {
  if (saving.value || !editor.value) return
  saving.value = true
  saveError.value = ''
  try {
    if (!await editor.value.validate().catch(() => false)) return
    const common = { client_request_id: clientRequestId, quantity: form.quantity.trim() }
    if (inbound.value) {
      await receiveConsumable({
        ...common,
        name: form.name.trim(), specification: form.specification.trim(), unit: form.unit.trim(),
        supplier_name: form.supplier_name.trim(), unit_price: form.unit_price.trim() || null,
      })
    } else {
      await issueConsumable({
        ...common, consumable_id: form.consumable_id, recipient_name: form.recipient_name.trim(),
      })
    }
    ElMessage.success(`${editorTitle.value}已保存`)
    editorOpen.value = false
    await loadStock()
    if (historyItem.value) void loadHistory(historyItem.value.id)
  } catch (error) {
    saveError.value = workbenchErrorMessage(error, '保存收发记录', true)
  } finally {
    saving.value = false
  }
}

onMounted(loadStock)
</script>

<template>
  <section class="erp-glass-list consumable-page">
    <section v-glass-spotlight class="erp-list-filter">
      <header class="erp-list-heading consumable-heading">
        <h1>耗材管理</h1>
        <div v-if="canRegister" class="consumable-actions">
          <ElButton type="primary" class="erp-button-motion" @click="openEditor(true)">耗材入库</ElButton>
          <ElButton class="erp-button-motion" @click="openEditor(false)">耗材出库</ElButton>
        </div>
      </header>
    </section>

    <div class="consumable-workspace">
      <section class="erp-list-data consumable-summary-pane">
        <div class="erp-list-toolbar">
          <span class="consumable-pane-title">耗材汇总</span>
        </div>
        <ElAlert v-if="stockError" :title="stockError" type="error" :closable="false">
          <ElButton link @click="loadStock">重试</ElButton>
        </ElAlert>
        <div class="erp-list-table-frame">
          <ElTable v-loading="stockLoading" :data="stock" height="100%" row-key="id" highlight-current-row
            :current-row-key="historyItem?.id" class="consumable-summary-table" empty-text="暂无耗材库存"
            @row-click="showHistory">
            <ElTableColumn prop="name" label="耗材名称" min-width="140" show-overflow-tooltip />
            <ElTableColumn prop="specification" label="规格" min-width="120" show-overflow-tooltip />
            <ElTableColumn prop="unit" label="单位" width="80" />
            <ElTableColumn label="累计入库" width="104" align="right">
              <template #default="{ row }">{{ compactDecimal(row.total_in) }}</template>
            </ElTableColumn>
            <ElTableColumn label="累计出库" width="104" align="right">
              <template #default="{ row }">{{ compactDecimal(row.total_out) }}</template>
            </ElTableColumn>
            <ElTableColumn label="现存数量" width="104" align="right">
              <template #default="{ row }">{{ compactDecimal(row.available_quantity) }}</template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="124" align="center" fixed="right">
              <template #default="{ row }">
                <ElButton class="consumable-detail-btn" @click.stop="showHistory(row)">查看明细</ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </div>
        <footer class="erp-list-footer">
          <span>共 {{ stockTotal }} 条</span>
          <ElPagination v-model:current-page="stockPage" :total="stockTotal" layout="prev, pager, next" :page-size="20"
            @current-change="loadStock" />
        </footer>
      </section>

      <section class="erp-list-data consumable-detail-pane">
        <div class="erp-list-toolbar consumable-detail-toolbar">
          <div class="consumable-detail-heading">
            <span class="consumable-pane-title">
              {{ historyItem ? `${historyItem.name} · ${historyItem.specification}` : '收发明细' }}
            </span>
            <span v-if="historyItem" class="consumable-pane-meta">
              现存 {{ compactDecimal(historyItem.available_quantity) }} {{ historyItem.unit }}
            </span>
          </div>
          <div v-if="historyItem" class="erp-list-tabs" role="group" aria-label="收发类型筛选">
            <button type="button" :class="{ 'is-active': historyDirection === '' }" :aria-pressed="historyDirection === ''"
              @click="changeHistoryDirection('')">全部</button>
            <button type="button" :class="{ 'is-active': historyDirection === 'IN' }" :aria-pressed="historyDirection === 'IN'"
              @click="changeHistoryDirection('IN')">入库</button>
            <button type="button" :class="{ 'is-active': historyDirection === 'OUT' }" :aria-pressed="historyDirection === 'OUT'"
              @click="changeHistoryDirection('OUT')">出库</button>
          </div>
        </div>
        <ElAlert v-if="historyError && historyItem" class="consumable-alert" :title="historyError" type="error" :closable="false">
          <ElButton link @click="loadHistory(historyItem.id)">重试</ElButton>
        </ElAlert>
        <div class="erp-list-table-frame">
          <div v-if="!historyItem" class="consumable-detail-empty">暂无耗材记录</div>
          <ElTable v-else v-loading="historyLoading" :data="history" height="100%" row-key="id">
            <ElTableColumn label="收发时间" width="172">
              <template #default="{ row }">
                <span :title="row.source_reference">{{ row.source_reference ? (row.source_date ?? '—') : dateTime.format(new Date(row.created_at)) }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn label="收发" width="84">
              <template #default="{ row }">{{ row.direction === 'IN' ? '入库' : '出库' }}</template>
            </ElTableColumn>
            <ElTableColumn :label="`数量（${historyItem.unit}）`" width="116" align="right">
              <template #default="{ row }">{{ compactDecimal(row.quantity) }}</template>
            </ElTableColumn>
            <ElTableColumn label="供应商" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ row.supplier_name || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="单价" width="96" align="right">
              <template #default="{ row }">{{ row.unit_price !== null && row.unit_price !== '' ? compactDecimal(row.unit_price) : '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="领用人" width="104" show-overflow-tooltip>
              <template #default="{ row }">{{ row.recipient_name || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="操作人" width="104" show-overflow-tooltip>
              <template #default="{ row }">{{ row.actor_name || '—' }}</template>
            </ElTableColumn>
            <template #empty>
              <div class="consumable-table-empty">
                <span>{{ historyDirection ? '当前筛选下暂无记录' : '暂无收发记录' }}</span>
                <ElButton v-if="historyDirection" class="erp-button-motion" @click="changeHistoryDirection('')">查看全部</ElButton>
              </div>
            </template>
          </ElTable>
        </div>
        <footer class="erp-list-footer">
          <span v-if="historyItem">共 {{ historyTotal }} 条</span>
          <ElPagination v-if="historyItem" v-model:current-page="historyPage" :total="historyTotal" layout="prev, pager, next" :page-size="20"
            @current-change="loadHistory(historyItem.id)" />
        </footer>
      </section>
    </div>

    <AppWindowDialog v-model="editorOpen" :title="editorTitle" width="650px" :height="340" destroy-on-close
      :show-close="!saving" :close-on-press-escape="!saving" :close-on-click-modal="false">
      <ElAlert v-if="saveError" class="consumable-alert" :title="saveError" type="error" :closable="false" />
      <ElAlert v-if="optionsError" class="consumable-alert" :title="optionsError" type="error" :closable="false">
        <ElButton link @click="loadOptions">重试</ElButton>
      </ElAlert>
      <ElForm ref="editor" :model="form" :disabled="saving" label-position="top" class="consumable-form" @submit.prevent="save">
        <template v-if="inbound">
          <ElFormItem label="耗材名称" prop="name" :rules="required">
            <ElAutocomplete v-model="form.name" maxlength="200" :fetch-suggestions="suggest('name')"
              :debounce="0" :suffix-icon="ArrowDown" clearable placeholder="选择或输入" />
          </ElFormItem>
          <ElFormItem label="规格" prop="specification" :rules="required">
            <ElAutocomplete v-model="form.specification" maxlength="200" :validate-event="!!form.specification"
              :fetch-suggestions="suggest('specification')"
              :debounce="0" :suffix-icon="ArrowDown" clearable placeholder="选择或输入" />
          </ElFormItem>
          <ElFormItem label="单位" prop="unit" :rules="required">
            <ElAutocomplete v-model="form.unit" maxlength="30" :fetch-suggestions="suggest('unit')" :validate-event="!!form.unit"
              :debounce="0" :suffix-icon="ArrowDown" clearable placeholder="选择或输入" />
          </ElFormItem>
        </template>
        <ElFormItem v-else class="consumable-form-wide" label="耗材及规格" prop="consumable_id" :rules="required">
          <ElSelect v-model="form.consumable_id" filterable :loading="!!optionsRequest" placeholder="选择耗材及规格">
            <ElOption v-for="item in options.data" :key="item.id" :value="item.id"
              :label="`${item.name} · ${item.specification}（${item.unit}）`" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem :label="inbound ? '本次入库数量' : '本次出库数量'" prop="quantity" :rules="required">
          <ElInput v-model="form.quantity" inputmode="decimal" maxlength="19" />
        </ElFormItem>
        <template v-if="inbound">
          <ElFormItem label="供应商" prop="supplier_name" :rules="required">
            <ElAutocomplete v-model="form.supplier_name" maxlength="255" :fetch-suggestions="suggest('supplier_name')"
              :debounce="0" :suffix-icon="ArrowDown" clearable
              :placeholder="optionsRequest || historyValues.supplier_name.length ? '选择或输入' : '暂无记录，可直接输入'" />
          </ElFormItem>
          <ElFormItem label="单价" prop="unit_price">
            <ElInput v-model="form.unit_price" inputmode="decimal" maxlength="19" placeholder="选填" />
          </ElFormItem>
        </template>
        <ElFormItem v-else label="领用人" prop="recipient_name" :rules="required">
          <ElInput v-model="form.recipient_name" maxlength="150" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton :disabled="saving" @click="editorOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="saving" :disabled="!inbound && !!optionsRequest" @click="save">保存</ElButton>
      </template>
    </AppWindowDialog>
  </section>
</template>

<style scoped>
.erp-list-filter .consumable-heading { margin: 0; flex-wrap: wrap; }
.consumable-actions { display: flex; gap: 8px; margin-left: auto; }
.consumable-workspace {
  display: grid;
  grid-template-columns: minmax(480px, 1fr) minmax(0, 1.2fr);
  gap: 14px;
  flex: 1;
  min-height: 0;
}
.consumable-summary-pane, .consumable-detail-pane { min-width: 0; min-height: 0; }
.consumable-pane-title { font-size: 14px; font-weight: 600; color: var(--erp-color-text-primary); }
.consumable-pane-meta { font-size: 12px; color: var(--erp-color-text-secondary); }
.consumable-detail-toolbar { justify-content: space-between; }
.consumable-detail-heading { display: flex; align-items: baseline; gap: 8px; min-width: 0; }
.consumable-summary-table :deep(.el-table__row) { cursor: pointer; }
.consumable-detail-btn { height: 32px; min-height: 32px; padding: 0 12px; font-size: 12px; border-radius: var(--erp-radius-control); }
.consumable-detail-empty, .consumable-table-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 16px;
  color: var(--erp-color-text-secondary);
  font-size: 13px;
}
.consumable-alert { margin-bottom: 12px; }
.consumable-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 16px; }
.consumable-form-wide { grid-column: 1 / -1; }
.consumable-form :deep(.el-select), .consumable-form :deep(.el-autocomplete) { width: 100%; }
@media (max-width: 1100px) {
  .consumable-page { height: auto; }
  .consumable-workspace { grid-template-columns: minmax(0, 1fr); flex: none; }
  .consumable-summary-pane, .consumable-detail-pane { height: 420px; }
}
@media (max-width: 640px) {
  .consumable-form { grid-template-columns: minmax(0, 1fr); }
}
</style>
