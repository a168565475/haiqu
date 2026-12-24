<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { fetchOutsourcingQualityReceipt, confirmOutsourcingQuality, reopenOutsourcingQuality } from '@/api/outsourcingQuality'
import type { DispositionKind, OutsourcingQualityDetail, OutsourcingQualityLine } from '@/types/outsourcingQuality'
import { compactDecimal } from '@/utils/compactDecimal'
import { decimalText, decimalUnits } from '@/utils/outsourcingQuantities'
import { formatTime } from '@/views/procurement/purchaseOrderDetailDisplay'

const props = defineProps<{ id: string; edit: boolean; readOnly?: boolean }>()
const emit = defineEmits<{ close: []; updated: [] }>()
type QualityRow = OutsourcingQualityLine & { defective: string; reason: string; zone: string | null }
const detail = ref<OutsourcingQualityDetail>()
const rows = ref<QualityRow[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const needsRefresh = ref(false)
// 刚确认完这一批
const finished = ref(false)
let active = true
let reopenPromptOpen = false
const editable = computed(() => !props.readOnly && props.edit && detail.value?.can_confirm && detail.value.status === 'PENDING')

function accepted(row: QualityRow) {
  const received = decimalUnits(row.received_quantity)
  const defective = decimalUnits(row.defective)
  if (received === null || defective === null || defective > received) return ''
  if (defective % 10000n) return ''
  return compactDecimal(decimalText(received - defective))
}
function destination(row: QualityRow): DispositionKind | null {
  const initial = decimalUnits(row.initial_defective_quantity)
  const defective = decimalUnits(row.defective)
  if (initial === null || defective === null || initial === defective) return null
  return defective > initial ? 'DEFECTIVE' : 'AVAILABLE'
}
const canSubmit = computed(() => editable.value && !loading.value && !saving.value && !needsRefresh.value
  && detail.value?.etag && rows.value.length && rows.value.every(row => {
    const kind = destination(row)
    return accepted(row) !== '' && (decimalUnits(row.defective) === 0n || row.reason.trim())
      && (!kind || detail.value!.disposition_zones[kind].some(zone => zone.id === row.zone))
  }))

function updateDefects(row: QualityRow, value: string) {
  const previous = destination(row)
  row.defective = value
  if (previous !== destination(row)) row.zone = null
}
function responseError(cause: unknown) {
  return (cause as { response?: { status: number; data?: { error?: { message: string } } } })?.response
}
async function load() {
  if (loading.value || saving.value) return
  loading.value = true
  error.value = ''
  try {
    const data = await fetchOutsourcingQualityReceipt(props.id)
    if (!active) return
    detail.value = data
    rows.value = data.lines.map(line => ({ ...line, defective: compactDecimal(line.defective_quantity ?? line.initial_defective_quantity),
      reason: data.status === 'CHECKED' ? line.defect_reason : line.initial_defect_reason, zone: line.target_zone_id }))
    needsRefresh.value = false
  } catch (cause) {
    if (active) error.value = responseError(cause)?.data?.error?.message || '外发回货明细加载失败，请重新读取。'
  } finally {
    if (active) loading.value = false
  }
}
function reopenMessage(receipt: OutsourcingQualityDetail) {
  const moves = receipt.lines.filter(row => row.target_zone_id).map(row => {
    const difference = decimalUnits(row.defective_quantity)! - decimalUnits(row.initial_defective_quantity)!
    const quantity = compactDecimal(decimalText(difference < 0n ? -difference : difference))
    return `${row.part_name || row.product_name}　${quantity} ${row.unit}　${row.target_zone_name} → ${row.zone_name}`
  })
  if (!moves.length) return '撤回后这批回货回到待检，本次没有需要反向调拨的库存。'
  return ['撤回后这批回货回到待检，系统将按原检验记录反向调拨。', ...moves,
    '请核实以上实物已移回原库区，再确认撤回。'].join('\n')
}
async function submit(action: 'confirm' | 'reopen') {
  const receipt = detail.value
  if (props.readOnly || !receipt || loading.value || saving.value || needsRefresh.value || !receipt.etag) return
  if (action === 'confirm' ? !canSubmit.value : receipt.status !== 'CHECKED' || !receipt.can_reopen) return
  saving.value = true
  error.value = ''
  try {
    if (action === 'reopen') {
      reopenPromptOpen = true
      await ElMessageBox.confirm(reopenMessage(receipt), '撤回外发检验', {
        type: 'warning', confirmButtonText: '确认撤回', cancelButtonText: '取消', customClass: 'outsourcing-quality-reopen-prompt',
      })
      reopenPromptOpen = false
      if (!active) return
      await reopenOutsourcingQuality(props.id, receipt.etag)
    } else {
      const lines = rows.value.map(row => ({ id: row.id, accepted_quantity: accepted(row), defective_quantity: row.defective.trim(),
        defect_reason: decimalUnits(row.defective) === 0n ? '' : row.reason.trim(), target_zone_id: destination(row) ? row.zone : null }))
      await confirmOutsourcingQuality(props.id, lines, receipt.etag)
    }
    if (active) { finished.value = action === 'confirm'; ElMessage.success(action === 'confirm' ? '外发品质确认完成。' : '已撤回检验，回货已转回待检。'); emit('updated') }
  } catch (cause) {
    if (!active || cause === 'cancel' || cause === 'close') return
    const response = responseError(cause)
    needsRefresh.value = !response || response.status >= 500 || response.status === 412 || response.status === 428
    error.value = response?.data?.error?.message || '未收到明确的确认结果，请重新读取本批记录。'
  } finally {
    reopenPromptOpen = false
    if (active) saving.value = false
  }
}
function close() { if (!saving.value) emit('close') }
// 新前端的操作引导按这些状态说明还差什么，只读不改
defineExpose({ detail, rows, loading, saving, error, needsRefresh, editable, canSubmit, finished, accepted, destination })
onMounted(load)
onBeforeUnmount(() => { active = false; if (reopenPromptOpen) ElMessageBox.close() })
</script>

<template>
  <AppWindowDialog :model-value="true" :title="editable ? '外发回货品质确认' : '外发回货检验详情'" width="85vw" :height="590"
    :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving" @update:model-value="close">
    <div v-loading="loading" class="quality-body">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <ElButton v-if="needsRefresh || !detail" link @click="load">重新读取</ElButton>
      </ElAlert>
      <template v-if="detail">
        <dl class="receipt-info">
          <div><dt>生产任务单号</dt><dd>{{ detail.production_task_number || '—' }}</dd></div>
          <div><dt>回货单号</dt><dd>{{ detail.receipt_number }}</dd></div>
          <div><dt>外发单号</dt><dd>{{ detail.order_number }}</dd></div>
          <div><dt>回货日期</dt><dd>{{ detail.receipt_date }}</dd></div>
          <div><dt>工艺</dt><dd>{{ detail.craft_name || '—' }}</dd></div>
          <div><dt>登记人</dt><dd>{{ detail.received_by_name || '—' }}</dd></div>
          <div><dt>状态</dt><dd>{{ detail.status === 'PENDING' ? '待检' : '已检验' }}</dd></div>
          <template v-if="detail.status === 'CHECKED'">
            <div><dt>检验人</dt><dd>{{ detail.checked_by_name }}</dd></div>
            <div><dt>检验时间</dt><dd>{{ formatTime(detail.checked_at) }}</dd></div>
          </template>
        </dl>
        <ElTable :data="rows" row-key="id" border data-testid="outsourcing-quality-lines">
          <ElTableColumn prop="product_name" label="产品" min-width="138" show-overflow-tooltip />
          <ElTableColumn prop="part_name" label="部件" min-width="130" show-overflow-tooltip />
          <ElTableColumn prop="factory_name" label="加工厂" min-width="145" show-overflow-tooltip />
          <ElTableColumn prop="zone_name" label="原库区" min-width="120" />
          <ElTableColumn label="实收" width="90" align="right"><template #default="{ row }">{{ compactDecimal(row.received_quantity) }}</template></ElTableColumn>
          <ElTableColumn prop="unit" label="单位" width="65" />
          <ElTableColumn label="原登记不良" width="106" align="right"><template #default="{ row }">{{ compactDecimal(row.initial_defective_quantity) }}</template></ElTableColumn>
          <ElTableColumn label="合格数" width="100" align="right"><template #default="{ row }">{{ editable ? accepted(row) || '—' : compactDecimal(row.accepted_quantity) }}</template></ElTableColumn>
          <ElTableColumn label="不良数" min-width="112" align="right"><template #default="{ row }">
            <div v-if="editable">
              <ElInput :model-value="row.defective" inputmode="numeric" :disabled="saving" aria-label="不良数量" @update:model-value="updateDefects(row, $event)" />
              <small v-if="accepted(row) === ''" class="invalid-quantity">请填 0 至 {{ compactDecimal(row.received_quantity) }} 的整数</small>
            </div>
            <template v-else>{{ compactDecimal(row.defective_quantity) }}</template>
          </template></ElTableColumn>
          <ElTableColumn label="不良原因" min-width="175"><template #default="{ row }">
            <ElInput v-if="editable" v-model="row.reason" maxlength="2000" aria-label="不良原因" :disabled="saving || decimalUnits(row.defective) === 0n" />
            <template v-else>{{ row.reason || '—' }}</template>
          </template></ElTableColumn>
          <ElTableColumn label="调整后移入库区" min-width="176"><template #default="{ row }">
            <ElSelect v-if="editable && destination(row)" v-model="row.zone" :disabled="saving" aria-label="移入库区"
              :placeholder="destination(row) === 'DEFECTIVE' ? '选择不良品库区' : '选择可用半成品库区'" no-data-text="暂无可用的目标库区">
              <ElOption v-for="zone in detail.disposition_zones[destination(row)!]" :key="zone.id" :value="zone.id" :label="zone.name" />
            </ElSelect>
            <template v-else>{{ row.target_zone_name || '—' }}</template>
          </template></ElTableColumn>
        </ElTable>
      </template>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="close">关闭</ElButton>
      <ElButton v-if="editable" data-testid="confirm-quality" type="primary" :disabled="!canSubmit" :loading="saving" @click="submit('confirm')">确认质检</ElButton>
      <ElButton v-if="!readOnly && detail?.status === 'CHECKED' && detail.can_reopen" data-testid="reopen-quality" type="warning" plain
        :disabled="loading || saving || needsRefresh" @click="submit('reopen')">撤回检验</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.quality-body { min-height: 110px; }
.receipt-info { display: flex; flex-wrap: wrap; gap: 8px 24px; margin: 0 0 16px; }
.receipt-info div { display: flex; align-items: baseline; gap: 8px; }
.receipt-info dt { color: var(--el-text-color-secondary); }
.receipt-info dd { margin: 0; font-weight: 500; }
.invalid-quantity { color: var(--el-color-danger); }
:global(.outsourcing-quality-reopen-prompt .el-message-box__message) { white-space: pre-line; max-height: 50vh; overflow-y: auto; }
</style>
