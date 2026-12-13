<script setup lang="ts">
import SchedulePlanFields from '@/components/productionScheduling/SchedulePlanFields.vue'
import { commonProductPlan, craftFields, milestoneFields, planValidationMessage, productPlan, scheduleWriteItem,
  type BatchPlanFields, type PlanCraftOption, type ProductPlan } from '@/components/productionScheduling/productPlan'
import ProtectedImage from '@/components/common/ProtectedImage.vue'
import { computed, onMounted, reactive, ref } from 'vue'
import { AxiosError } from 'axios'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import { createSchedulesBatch, fetchSchedule, fetchScheduleOptions, fetchTaskCandidate, scheduleProductImageUrl, updateSchedule } from '@/api/productionScheduling'
import productImagePlaceholder from '@/assets/productionScheduling/product-image-placeholder.png'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import BatchScheduleFillDialog from '@/components/productionScheduling/BatchScheduleFillDialog.vue'
import ProductionTaskSelectDialog from '@/components/productionScheduling/ProductionTaskSelectDialog.vue'
import type { ScheduleProduct, ScheduleTaskCandidate, ScheduleTaskProduct, ScheduleWriteItem } from '@/types/productionScheduling'

interface TaskDraft extends ScheduleTaskCandidate {
  sharedPlan: Partial<ProductPlan>
}
interface Draft extends Pick<ScheduleWriteItem, 'product_line_id' | 'planned_quantity'> {
  selected: boolean
  source_quantity: number
  task: TaskDraft
  product: ScheduleTaskProduct
  originalPlan?: ProductPlan
}

const route = useRoute()
const router = useRouter()
const scheduleId = computed(() => typeof route.params.scheduleId === 'string' ? route.params.scheduleId : '')
const isEditing = computed(() => Boolean(scheduleId.value))
const loading = ref(true)
const saving = ref(false)
const taskDialogVisible = ref(false)
const changeTaskConfirmVisible = ref(false)
const batchDialogVisible = ref(false)
const selectedTasks = ref<TaskDraft[]>([])
const selectedTask = computed(() => selectedTasks.value[0] || null)
const crafts = ref<PlanCraftOption[]>([])
const drafts = reactive<Draft[]>([])
const etag = ref('')
const errorMessage = ref('')
const createRequestIds = ref<Record<string, string>>({})
const selectedRows = computed(() => drafts.filter(item => item.selected))
const productRows = computed(() => drafts.map(item => ({ item, plan: resolvedPlan(item) })))
const craftNames = computed(() => new Map(crafts.value.map(craft => [craft.id, craft.name])))

function errorText(error: unknown) {
  if (!(error instanceof AxiosError)) return error instanceof Error ? error.message : '保存排产失败。'
  const data = error.response?.data as { error?: { message?: string }; detail?: string } | undefined
  if (error.response?.status === 412) return data?.error?.message || data?.detail || '排产版本已更新。填写已保留，请先在排产列表核对。'
  return data?.error?.message || data?.detail || '保存排产失败。'
}
function productDraft(task: TaskDraft, product: ScheduleTaskProduct, saved?: ScheduleProduct): Draft {
  return { product_line_id: product.id, planned_quantity: saved?.planned_quantity ?? product.quantity,
    selected: isEditing.value ? !!saved : product.bom_status === 'VERIFIED', source_quantity: product.quantity,
    task, product, originalPlan: saved ? productPlan(saved) : undefined }
}
function resolvedPlan(item: Draft): ProductPlan {
  return { ...(item.originalPlan ?? productPlan()), ...item.task.sharedPlan }
}
function selectedPlan(task: TaskDraft) {
  const selected = selectedRows.value.filter(item => item.task.id === task.id)
  return isEditing.value && selected.length ? commonProductPlan(selected.map(resolvedPlan)) : task.sharedPlan
}
function setSelected(item: Draft, selected: boolean) {
  if (selected && isEditing.value && !item.originalPlan) {
    item.originalPlan = { ...productPlan(), ...selectedPlan(item.task) }
  }
  item.selected = selected
}
function productBlocker(item: Draft) {
  if (item.product.bom_status === 'VERIFIED') return ''
  return item.product.bom_status === 'NOT_CREATED' ? '未建立 BOM，暂不可排产' : '最新 BOM 未确认，暂不可排产'
}
function selectTasks(tasks: ScheduleTaskCandidate[]) {
  selectedTasks.value = tasks.map(task => ({ ...task, sharedPlan: productPlan() }))
  drafts.splice(0, drafts.length, ...selectedTasks.value.flatMap(task => (task.products || []).map(product => productDraft(task, product))))
  createRequestIds.value = Object.fromEntries(tasks.map(task => [task.id, createRequestIds.value[task.id] || window.crypto.randomUUID()]))
}
function openTaskDialog() {
  if (selectedTasks.value.length && drafts.length) {
    changeTaskConfirmVisible.value = true
    return
  }
  taskDialogVisible.value = true
}
function useProductImageFallback(event: Event) {
  const image = event.currentTarget as HTMLImageElement
  if (image.dataset.fallbackApplied === 'true') return
  image.dataset.fallbackApplied = 'true'
  image.src = productImagePlaceholder
  image.classList.add('is-placeholder')
}
function confirmChangeTask() {
  changeTaskConfirmVisible.value = false
  taskDialogVisible.value = true
}
function uniqueText(values: Array<string | null | undefined>) {
  const unique = [...new Set(values.filter((value): value is string => Boolean(value)))]
  if (!unique.length) return '—'
  return unique.length > 2 ? `${unique.slice(0, 2).join('、')}等 ${unique.length} 项` : unique.join('、')
}
function dateRange(values: Array<string | null | undefined>) {
  const unique = [...new Set(values.filter((value): value is string => Boolean(value)))].sort()
  if (!unique.length) return '—'
  return unique.length === 1 ? unique[0] : `${unique[0]} 至 ${unique[unique.length - 1]}`
}
const taskNumberText = computed(() => uniqueText(selectedTasks.value.map(task => task.task_number)))
const deliveryDateText = computed(() => dateRange(selectedTasks.value.map(task => task.delivery_date)))
const orderDateText = computed(() => dateRange(selectedTasks.value.map(task => task.order_date)))
const salespersonText = computed(() => uniqueText(selectedTasks.value.map(task => task.salesperson_name)))
const followerText = computed(() => uniqueText(selectedTasks.value.flatMap(task => task.follower_names)))
function applyBatch({ planned_start_date, planned_end_date, ...fields }: BatchPlanFields) {
  const tasks = new Set(selectedRows.value.map(item => item.task))
  for (const task of tasks) {
    if (planned_start_date) task.planned_start_date = planned_start_date
    if (planned_end_date) task.planned_end_date = planned_end_date
    Object.assign(task.sharedPlan, fields)
  }
}
function validate() {
  if (!selectedTasks.value.length) return '请选择生产任务单。'
  if (!selectedRows.value.length) return '请至少勾选一个产品。'
  const blockedTask = selectedTasks.value.find(task => task.scheduling_ready === false)
  if (blockedTask) return blockedTask.scheduling_blockers?.join('，') || '该任务暂不可排产。'
  const emptyTask = selectedTasks.value.find(task => (
    !selectedRows.value.some(item => item.task.id === task.id)
  ))
  if (emptyTask) return `生产任务单 ${emptyTask.task_number} 至少勾选一个产品。`
  for (const [index, item] of selectedRows.value.entries()) {
    if (item.product.bom_status !== 'VERIFIED') return `${item.product.product_name}：${productBlocker(item)}。`
    if (!Number.isInteger(item.planned_quantity) || item.planned_quantity < 1 || item.planned_quantity > item.source_quantity) return `第 ${index + 1} 个产品的排产数量必须是 1 到 ${item.source_quantity} 的整数。`
    const message = planValidationMessage(resolvedPlan(item))
    if (message) return item.product.product_name + '：' + message
  }
  return ''
}
function payloadItems(taskId: string): ScheduleWriteItem[] {
  return selectedRows.value
    .filter(item => item.task.id === taskId)
    .map(item => scheduleWriteItem(item, resolvedPlan(item)))
}
async function save() {
  if (saving.value) return
  const message = validate()
  if (message) { ElMessage.warning(message); return }
  saving.value = true
  errorMessage.value = ''
  try {
    if (isEditing.value) {
      const task = selectedTask.value!
      const result = await updateSchedule(scheduleId.value, {
        source_revision_hash: task.source_revision_hash, items: payloadItems(task.id),
        planned_start_date: task.planned_start_date, planned_end_date: task.planned_end_date,
      }, etag.value)
      ElMessage.success('排产计划已更新')
      void router.replace(`/workshop/scheduling/${result.data.id}`)
      return
    }
    const result = await createSchedulesBatch({
      schedules: selectedTasks.value.map(task => ({
        production_task_id: task.id,
        planned_start_date: task.planned_start_date, planned_end_date: task.planned_end_date,
        source_revision_hash: task.source_revision_hash,
        client_request_id: createRequestIds.value[task.id],
        items: payloadItems(task.id),
      })),
    })
    ElMessage.success(`已批量生成 ${result.data.length} 张排产计划`)
    void router.replace(result.data.length === 1 ? `/workshop/scheduling/${result.data[0].id}` : '/workshop/scheduling')
  } catch (error) { errorMessage.value = errorText(error) } finally { saving.value = false }
}
async function loadEditing() {
  const result = await fetchSchedule(scheduleId.value)
  etag.value = result.etag
  const source = await fetchTaskCandidate(result.data.production_task_id)
  const savedProducts = result.data.products
  const task = { ...source, sharedPlan: commonProductPlan(savedProducts.map(productPlan)) }
  selectedTasks.value = [task]
  const byLine = new Map(savedProducts.map(item => [item.product_line_id, item]))
  drafts.splice(0, drafts.length, ...(source.products || []).map(product => productDraft(task, product, byLine.get(product.id))))
  const knownCrafts = new Set(crafts.value.map(craft => craft.id))
  for (const craft of savedProducts.flatMap(product => product.crafts)) {
    if (!knownCrafts.has(craft.id)) {
      crafts.value.push({ ...craft, disabled: true })
      knownCrafts.add(craft.id)
    }
  }
}
onMounted(async () => {
  try { crafts.value = (await fetchScheduleOptions()).crafts; if (isEditing.value) await loadEditing() }
  catch (error) { errorMessage.value = errorText(error) }
  finally { loading.value = false }
})
</script>

<template>
  <section v-loading="loading || saving" class="schedule-page schedule-form erp-glass-form" data-testid="production-scheduling-form">
    <header class="schedule-heading"><div><h1>{{ isEditing ? '编辑排产' : '新增排产' }}</h1></div></header>
    <ElAlert v-if="errorMessage" type="error" :title="errorMessage" show-icon :closable="false" />
    <section class="schedule-section basic-section">
      <header><h2>基本信息</h2></header>
      <div class="basic-grid">
        <label><span>生产任务单</span><div class="source-picker"><strong :title="taskNumberText">{{ taskNumberText }}</strong><ElButton v-if="!isEditing" link type="primary" @click="openTaskDialog">{{ selectedTasks.length ? '更换' : '选择任务单' }}</ElButton></div></label>
        <label><span>交货日期</span><strong>{{ deliveryDateText }}</strong></label>
        <label><span>下单日期</span><strong>{{ orderDateText }}</strong></label>
        <label><span>业务员</span><strong>{{ salespersonText }}</strong></label>
        <label><span>跟单员</span><strong>{{ followerText }}</strong></label>
      </div>
      <SchedulePlanFields v-for="task in selectedTasks" :key="task.id"
        v-model:start="task.planned_start_date" v-model:end="task.planned_end_date" :plan="selectedPlan(task)" :crafts="crafts"
        :selected-count="selectedRows.filter(item => item.task.id === task.id).length"
        :task-number="selectedTasks.length > 1 ? task.task_number : undefined" @change="Object.assign(task.sharedPlan, $event)" />
    </section>
    <section class="schedule-section detail-section">
      <header><div><h2>产品排产明细</h2><span>共 {{ selectedRows.length }} 项</span></div><ElButton v-if="selectedTasks.length > 1" :disabled="!selectedRows.length" @click="batchDialogVisible = true">批量填入（已选择 {{ selectedRows.length }} 项）</ElButton></header>
      <div class="schedule-entry-table">
        <table class="erp-table-editor">
          <colgroup><col class="sequence-col" /><col class="product-col" /><col class="source-quantity-col" /><col class="planned-quantity-col" /><col class="specification-col" /><col class="material-col" /><col class="date-col" span="4" /><col class="internal-craft-col" /><col class="external-craft-col" /></colgroup>
          <thead><tr><th>序号</th><th>产品信息</th><th>订单数量</th><th>排产数量</th><th>产品规格</th><th>材质</th><th>材料入库时间</th><th>金工回货时间</th><th>车缝回货时间</th><th>成品入库时间</th><th>厂内工艺</th><th>厂外工艺</th></tr></thead><tbody>
          <tr v-for="({ item, plan }, index) in productRows" :key="item.product_line_id">
            <td><ElCheckbox :model-value="item.selected" :disabled="item.product.bom_status !== 'VERIFIED'" :aria-label="`选择${item.product.product_name}`"
              @update:model-value="setSelected(item, Boolean($event))"><span class="entry-sequence">{{ index + 1 }}</span></ElCheckbox></td>
            <td>
              <div class="entry-product" :title="`${item.product.item_number || '—'}｜${item.product.product_name || '—'}｜${(item.product.specification_display ?? item.product.specification) || '—'}｜${item.product.color_name || '—'}`">
                <ProtectedImage
                  :src="item.product.image_file_id ? scheduleProductImageUrl(item.task.id, item.product.image_file_id) : productImagePlaceholder"
                  :class="{ 'is-placeholder': !item.product.image_file_id }"
                  :alt="`${item.product.product_name || '产品'}图片`"
                  @error="useProductImageFallback"
                />
                <div><strong>{{ item.product.item_number || '—' }}</strong><small>{{ item.task.task_number }} · {{ item.product.product_name || '—' }} · {{ item.product.color_name || '—' }}</small><small v-if="productBlocker(item)" class="product-blocker">{{ productBlocker(item) }}</small></div>
              </div>
            </td>
            <td><strong class="entry-source-quantity">{{ item.source_quantity.toLocaleString('zh-CN') }} {{ item.product.unit_name }}</strong></td>
            <td><ElInputNumber v-model="item.planned_quantity" :disabled="!item.selected || item.product.bom_status !== 'VERIFIED'" :min="1" :max="item.source_quantity" :step="1" :precision="0" :controls="false" /><small class="quantity-limit">最多 {{ item.source_quantity }} {{ item.product.unit_name }}</small></td>
            <td><span class="entry-specification" :title="(item.product.specification_display ?? item.product.specification) || '—'">{{ (item.product.specification_display ?? item.product.specification) || '—' }}</span></td>
            <td><span class="entry-specification" :title="item.product.material || '—'">{{ item.product.material || '—' }}</span></td>
            <td v-for="field in milestoneFields" :key="field.key">{{ item.selected ? plan[field.key] || '—' : '—' }}</td>
            <td v-for="field in craftFields" :key="field.key">{{ item.selected ? plan[field.key].map(id => craftNames.get(id)).join('、') || '—' : '—' }}</td>
          </tr>
        </tbody></table>
        <ElEmpty v-if="!drafts.length" description="请先选择生产任务单" :image-size="72" />
      </div>
    </section>
    <footer class="schedule-form-actions"><p>{{ isEditing ? '本单保存不代表开工或入库。' : '每张生产任务单分别生成一张排产计划，保存不代表开工或入库。' }}</p><div><ElButton @click="router.push(isEditing ? `/workshop/scheduling/${scheduleId}` : '/workshop/scheduling')">取消</ElButton><ElButton type="primary" :disabled="!isEditing && !selectedTasks.length" :loading="saving" @click="save">{{ isEditing ? '保存排产' : `批量生成排产（${selectedTasks.length}）` }}</ElButton></div></footer>
    <ProductionTaskSelectDialog v-model="taskDialogVisible" :selected-tasks="selectedTasks" @select="selectTasks" />
    <BatchScheduleFillDialog v-if="selectedTasks.length > 1" v-model="batchDialogVisible" :crafts="crafts" :selected-count="selectedRows.length" @apply="applyBatch" />
    <AppWindowDialog v-model="changeTaskConfirmVisible" title="确认更换任务单" :width="480" :height="236" class="schedule-confirm-dialog" destroy-on-close>
      <p>更换生产任务单后，当前排产明细将被清空。是否继续？</p>
      <template #footer><ElButton @click="changeTaskConfirmVisible = false">取消</ElButton><ElButton type="primary" @click="confirmChangeTask">继续更换</ElButton></template>
    </AppWindowDialog>
  </section>
</template>

<style lang="scss">@use '@/styles/productionScheduling.scss';</style>
<style scoped lang="scss">
.schedule-form {
  height: auto;
  min-height: 0;
  overflow: visible;
  color: var(--erp-color-text-primary);
  background: transparent;
  .basic-section > .schedule-plan-fields { padding: 16px 18px; border-top: 1px solid var(--erp-color-border-subtle); }
  .sequence-col { width: 64px; }
  .product-blocker { white-space: normal; }
}
</style>
