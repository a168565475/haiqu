<script setup lang="ts">
import PackagingPrintFiles from '@/views/procurement/PackagingPrintFiles.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowLeft, Download, VideoPlay } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { UploadFile } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import {
  createSupplierPurchaseSheetVersion,
  deleteSupplierPurchaseSheetLineImage,
  deleteSupplierPurchaseSheetSealImage,
  downloadSupplierPurchaseSheetXlsx,
  fetchSupplierPurchaseSheet,
  fetchSupplierPurchaseSheetPreview,
  publishSupplierPurchaseSheet,
  saveSupplierPurchaseSheetDisplay,
  supplierPurchaseSheetLineImageUrl,
  supplierPurchaseSheetSealImageUrl,
  uploadSupplierPurchaseSheetLineImage,
  uploadSupplierPurchaseSheetSealImage,
} from '@/api/purchaseOrders'
import { useAuthStore } from '@/stores/auth'
import { useProtectedResourceUrls } from '@/composables/useProtectedResourceUrl'
import PurchaseSheetPublishConfirm from '@/components/procurement/PurchaseSheetPublishConfirm.vue'
import PurchaseSheetOriginalPreview from '@/components/procurement/PurchaseSheetOriginalPreview.vue'
import publishedLock from '@/assets/procurement/published-lock.svg'
import { purchaseSheetPageStatus } from '@/composables/purchaseSheetPageStatus'
import type { PurchaseSheetPreview, SupplierPurchaseSheet, SupplierPurchaseSheetLine } from '@/types/purchaseOrder'
import { formatPurchaseSheetNumber } from '@/utils/purchaseSheetLineDisplay'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const loading = ref(false)
const publishing = ref(false)
const publishVisible = ref(false)
const publishError = ref('')
const publishBlocked = ref(false)
const loadError = ref('')
const sheet = ref<SupplierPurchaseSheet | null>(null)
const content = computed(() => sheet.value?.content_snapshot)
const etag = ref('')
const cellChanges = ref<Record<string, string>>({})
const restoredCells = ref(new Set<string>())
const selectedCell = ref('')
const selectedSavedCell = computed(() => Object.hasOwn(sheet.value?.content_snapshot.display_cells ?? {}, selectedCell.value))
const displayError = ref('')
const displayConflict = ref(false)
const pendingDisplayChanges = computed(() => displayConflict.value || restoredCells.value.size > 0 || Object.keys(cellChanges.value).length > 0)
const originalPreview = ref<PurchaseSheetPreview | null>(null)
const previewLoading = ref(false)
const previewError = ref('')
let previewRequest = 0
async function refreshOriginalPreview(): Promise<void> {
  if (!sheet.value) return
  const request = ++previewRequest
  previewLoading.value = true
  previewError.value = ''
  try {
    const result = await fetchSupplierPurchaseSheetPreview(sheet.value.id)
    if (request !== previewRequest) return
    originalPreview.value = result
  } catch (error) {
    if (request === previewRequest) previewError.value = apiErrorMessage(error, '采购表预览加载失败，请重试。')
  } finally {
    if (request === previewRequest) previewLoading.value = false
  }
}
function resetDisplayChanges(): void {
  displayError.value = ''
  displayConflict.value = false
  cellChanges.value = {}
  restoredCells.value.clear()
  selectedCell.value = ''
}

function toggleCellRestore(): void {
  if (!editable.value || !selectedSavedCell.value || busy.value) return
  if (!displayConflict.value) displayError.value = ''
  if (restoredCells.value.has(selectedCell.value)) restoredCells.value.delete(selectedCell.value)
  else restoredCells.value.add(selectedCell.value)
}

function changeCell(address: string, value: string, original: string): void {
  if (!editable.value || busy.value) return
  if (!displayConflict.value) displayError.value = ''
  if (value === original) delete cellChanges.value[address]
  else cellChanges.value[address] = value
}

async function saveDisplay(): Promise<void> {
  if (!sheet.value || !editable.value || displayConflict.value || !pendingDisplayChanges.value) return
  displayError.value = ''
  const id = sheet.value.id
  const displayCells = { ...sheet.value.content_snapshot.display_cells, ...cellChanges.value }
  for (const address of restoredCells.value) delete displayCells[address]
  try {
    const result = await saveSupplierPurchaseSheetDisplay(id, displayCells, etag.value)
    if (sheet.value?.id !== id) return
    sheet.value = result.data
    etag.value = result.etag
    resetDisplayChanges()
    ElMessage.success('采购表已保存。')
    await refreshOriginalPreview()
  } catch (error) {
    if (sheet.value?.id !== id) return
    displayConflict.value = (error as { response?: { status?: number } })?.response?.status === 412
    displayError.value = displayConflict.value ? '采购表已有更新，当前输入已保留。取消后可重新核对最新版本。' : apiErrorMessage(error, '采购表保存失败，请重试。')
  }
}

async function cancelDisplay(): Promise<void> {
  if (displayConflict.value) await load()
  else resetDisplayChanges()
}
const activeAction = ref(false)
const busy = computed(() => activeAction.value || publishing.value || loading.value)
const packaging = computed(() => sheet.value?.purchase_scope === 'PACKAGING')
const canManagePackaging = computed(() => auth.user?.is_superuser || auth.hasPermission('procurement.manage_packagingpurchase'))
const canEdit = computed(() => packaging.value ? canManagePackaging.value : auth.user?.is_superuser || auth.moduleCan('procurement.change_supplierpurchasesheet', 'procurement.add_purchaseorder'))
const canNewVersion = computed(() => packaging.value ? canManagePackaging.value : auth.moduleCan('procurement.add_supplierpurchasesheet', 'procurement.add_purchaseorder'))
const canPublish = computed(() => packaging.value ? canManagePackaging.value : auth.user?.is_superuser || auth.moduleCan('procurement.publish_supplierpurchasesheet', 'procurement.submit_purchaseorder'))
const sheetsQuery = computed(() => packaging.value
  ? { ...route.query, purchase_scope: 'PACKAGING', ...(route.query.batch_session_id || route.query.purchase_group_id ? {} : { purchase_order_id: sheet.value?.purchase_order_id || undefined }) }
  : { purchase_order_id: sheet.value?.purchase_order_id || undefined })
const editable = computed(() => sheet.value?.status === 'DRAFT' && canEdit.value)
const isPublished = computed(() => sheet.value?.status === 'PUBLISHED')
watch(sheet, value => { purchaseSheetPageStatus.value = value ? { id: value.id, status: value.status } : null })

// 将保存、附件和发布弹框串行处理，避免同一版本并发写入。
async function runAction(action: () => Promise<unknown>): Promise<void> {
  if (busy.value || publishVisible.value || !sheet.value || loadError.value) return
  activeAction.value = true
  try { await action() } finally { activeAction.value = false }
}
const autoSeal = computed(() => content.value?.order.source_type !== 'SAMPLE'
  && ['FABRIC', 'FOAM_CUTTING', 'AUXILIARY', 'PLASTIC_PART', 'WEBBING_ACTUAL_WEIGHT'].includes(sheet.value?.template_code || ''))
const imageLineIds = computed(() => new Set(
  (sheet.value?.line_images || []).map((item) => item.source_purchase_order_line_id),
))
const representativeImageLine = computed<SupplierPurchaseSheetLine | null>(() => {
  const lines = content.value?.lines || []
  return lines.find((line) => imageLineIds.value.has(line.source_purchase_order_line_id)) || lines[0] || null
})
const hasRepresentativeImage = computed(() => (
  representativeImageLine.value
    ? imageLineIds.value.has(representativeImageLine.value.source_purchase_order_line_id)
    : false
))
function apiErrorMessage(error: unknown, fallback: string): string {
  const response = (error as { response?: { status?: number; data?: { error?: { message?: string; field_errors?: Record<string, string[]> }; detail?: string } } })?.response
  if (response?.status === 412) return '采购表已被其他人修改，请刷新后再编辑。'
  const fieldError = response?.data?.error?.field_errors ? Object.values(response.data.error.field_errors).flat()[0] : ''
  return fieldError || response?.data?.error?.message || response?.data?.detail || fallback
}

function money(value: number | string | null): string {
  if (value === null) return '待结算'
  const raw = typeof value === 'number' ? value.toFixed(4) : String(value ?? '').trim()
  const parts = /^(\d+)(?:\.(\d{1,4}))?$/.exec(raw)
  if (!parts) return '¥—'
  const cents = (BigInt(parts[1]!) * 10000n + BigInt((parts[2] || '').padEnd(4, '0')) + 50n) / 100n
  return `¥${(cents / 100n).toString()}.${(cents % 100n).toString().padStart(2, '0')}`
}

async function load(): Promise<void> {
  previewRequest++
  originalPreview.value = null
  previewError.value = ''
  resetDisplayChanges()
  loading.value = true
  loadError.value = ''
  sheet.value = null
  etag.value = ''
  try {
    const result = await fetchSupplierPurchaseSheet(String(route.params.id || ''))
    sheet.value = result.data
    etag.value = result.etag
    await refreshOriginalPreview()
  } catch (error) {
    loadError.value = apiErrorMessage(error, '采购表加载失败。')
  } finally {
    loading.value = false
  }
}

async function publish(): Promise<void> {
  if (!sheet.value || sheet.value.status !== 'DRAFT' || !canPublish.value) return
  if (pendingDisplayChanges.value) return
  publishError.value = ''
  publishBlocked.value = false
  publishVisible.value = true
}

async function confirmPublish(): Promise<void> {
  if (!publishVisible.value || publishing.value || publishBlocked.value || !canPublish.value || sheet.value?.status !== 'DRAFT') return
  publishing.value = true
  publishError.value = ''
  try {
    const result = await publishSupplierPurchaseSheet(sheet.value.id, etag.value)
    sheet.value = result.data
    etag.value = result.etag
    publishVisible.value = false
    ElMessage.success('采购表已发布，当前版本已锁定为只读。')
    await refreshOriginalPreview()
  } catch (error) {
    publishError.value = apiErrorMessage(error, '采购表发布失败，请重试。')
    const status = (error as { response?: { status?: number } })?.response?.status
    publishBlocked.value = status === 412 || status === 403
  } finally {
    publishing.value = false
  }
}

function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}

async function downloadXlsx(): Promise<void> {
  if (!sheet.value) return
  if (pendingDisplayChanges.value) return
  try {
    saveBlob(await downloadSupplierPurchaseSheetXlsx(sheet.value.id), `${sheet.value.sheet_number}_V${sheet.value.version_number}.xlsx`)
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, 'Excel 下载失败。'))
  }
}

async function newVersion(): Promise<void> {
  if (!sheet.value || sheet.value.status !== 'PUBLISHED' || !canNewVersion.value) return
  try {
    const result = await createSupplierPurchaseSheetVersion(sheet.value.id, etag.value)
    ElMessage.success(`已创建 V${result.data.version_number} 草稿。`)
    await router.replace({ name: 'supplier-purchase-sheet-editor', params: { id: result.data.id } })
    await nextTick()
    await load()
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, '新版本创建失败。'))
  }
}

function validateImage(file: File): boolean {
  if (!['image/jpeg', 'image/png', 'image/gif', 'image/webp'].includes(file.type)) {
    ElMessage.warning('采购表图片仅支持 JPG、PNG、GIF 或 WebP。')
    return false
  }
  if (file.size <= 0 || file.size > 5 * 1024 * 1024) {
    ElMessage.warning('采购表图片必须大于 0 字节且不超过 5MB。')
    return false
  }
  return true
}

function lineImageUrl(lineId: string): string {
  if (!sheet.value) return ''
  return supplierPurchaseSheetLineImageUrl(sheet.value.id, lineId, sheet.value.updated_at)
}

function sealImageUrl(): string {
  if (!sheet.value?.seal_image) return ''
  return supplierPurchaseSheetSealImageUrl(sheet.value.id, sheet.value.updated_at)
}

const imageResources = useProtectedResourceUrls(() => [
  sealImageUrl(),
  hasRepresentativeImage.value && representativeImageLine.value ? lineImageUrl(representativeImageLine.value.source_purchase_order_line_id) : '',
])

async function uploadLineImage(file: UploadFile): Promise<void> {
  const line = representativeImageLine.value
  if (!line || !sheet.value || !file.raw || !editable.value || !validateImage(file.raw)) return
  try {
    const result = await uploadSupplierPurchaseSheetLineImage(
      sheet.value.id,
      line.source_purchase_order_line_id,
      file.raw,
      etag.value,
    )
    sheet.value = result.data
    etag.value = result.etag
    await refreshOriginalPreview()
    ElMessage.success('采购表图片已上传并登记。')
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, '采购表图片上传失败。'))
  }
}

async function removeLineImage(): Promise<void> {
  const line = representativeImageLine.value
  if (!line || !sheet.value || !editable.value) return
  try {
    await ElMessageBox.confirm('确认移除这条采购明细的图片吗？', '移除图片', {
      type: 'warning', confirmButtonText: '移除', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    const result = await deleteSupplierPurchaseSheetLineImage(
      sheet.value.id,
      line.source_purchase_order_line_id,
      etag.value,
    )
    sheet.value = result.data
    etag.value = result.etag
    await refreshOriginalPreview()
    ElMessage.success('采购表图片已移除。')
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, '采购表图片移除失败。'))
  }
}

async function uploadSealImage(file: UploadFile): Promise<void> {
  if (!sheet.value || !file.raw || !editable.value || !validateImage(file.raw)) return
  try {
    const result = await uploadSupplierPurchaseSheetSealImage(sheet.value.id, file.raw, etag.value)
    sheet.value = result.data
    etag.value = result.etag
    await refreshOriginalPreview()
    ElMessage.success('甲方盖章图片已上传并登记。')
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, '盖章图片上传失败。'))
  }
}

async function removeSealImage(): Promise<void> {
  if (!sheet.value || !editable.value || !sheet.value.seal_image) return
  try {
    await ElMessageBox.confirm('确认移除当前版本的甲方盖章图片吗？', '移除盖章图片', {
      type: 'warning', confirmButtonText: '移除', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    const result = await deleteSupplierPurchaseSheetSealImage(sheet.value.id, etag.value)
    sheet.value = result.data
    etag.value = result.etag
    await refreshOriginalPreview()
    ElMessage.success('甲方盖章图片已移除。')
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, '盖章图片移除失败。'))
  }
}

onMounted(() => void load())
onBeforeUnmount(() => { previewRequest++; purchaseSheetPageStatus.value = null })
</script>

<template>
  <section v-loading="loading" class="editor-page erp-glass-form" :class="{ 'is-published': isPublished }" :aria-busy="busy">
    <div v-if="loadError" class="load-error" role="alert"><span>{{ loadError }}</span><ElButton :disabled="loading" @click="load">重新加载</ElButton></div>
    <div v-if="isPublished" class="published-notice"><img :src="publishedLock" alt=""><strong>正式内容已锁定</strong><span>当前 V{{ sheet?.version_number }} 为只读版本，如需修改请创建新版本。</span></div>

    <div v-if="sheet && content" class="editor-layout" :inert="publishVisible || undefined">
      <aside class="published-info" aria-label="采购表信息">
        <ElButton class="panel-back-button" :icon="ArrowLeft" circle aria-label="返回供应商采购表" :disabled="busy || pendingDisplayChanges" @click="router.push({ name: 'supplier-purchase-sheets', query: sheetsQuery })" />
        <h2>采购表信息</h2>
        <dl class="published-fields">
          <div v-if="content.order.source_type === 'SAMPLE'"><dt>打样单号</dt><dd><strong>{{ content.order.source_number || '—' }}</strong></dd></div>
          <div v-else><dt>生产任务单号</dt><dd><strong>{{ content.order.production_task_number || sheet.production_task_number || '—' }}</strong></dd></div>
          <div><dt>采购表编号</dt><dd>{{ sheet.sheet_number }}</dd></div>
          <div><dt>当前版本</dt><dd class="published-status">V{{ sheet.version_number }} · {{ isPublished ? '已发布' : '草稿' }}</dd></div>
          <div><dt>合同模板</dt><dd>{{ sheet.template_name || '—' }}</dd></div>
          <div v-if="content.order.source_type !== 'SAMPLE'"><dt>销售订单</dt><dd>{{ content.order.sales_order_number || '—' }}</dd></div>
          <div><dt>采购日期</dt><dd>{{ content.purchase_date || '—' }}</dd></div>
          <div><dt>结算方式</dt><dd>{{ content.settlement_mode === 'ACTUAL_WEIGHT' ? '按实际重量结算' : '按数量和单价结算' }}</dd></div>
          <div><dt>采购记录金额</dt><dd class="published-amount">{{ money(sheet.total_amount) }} （共{{ content.lines.length }}项明细）</dd></div>
          <div><dt>税率</dt><dd>{{ content.tax_rate ? `${formatPurchaseSheetNumber(content.tax_rate)}%` : '—' }}</dd></div>
          <div><dt>运费承担方</dt><dd>{{ content.freight_bearer ? `${content.freight_bearer}承担` : '—' }}</dd></div>
        </dl>
        <div class="published-parties"><h2>甲方信息</h2><p>{{ content.buyer.name || '—' }}</p><h2>乙方信息</h2><p>{{ content.seller.name || '—' }}</p></div>
        <div class="published-other">
          <template v-if="packaging && sheet.print_files?.length">
            <h2>唛头 / 印刷附件</h2>
            <template v-for="line in content.lines" :key="line.source_purchase_order_line_id">
              <p v-if="sheet.print_files.some(file => file.purchase_line_id === line.source_purchase_order_line_id)">{{ line.part_name }}
                <PackagingPrintFiles :files="sheet.print_files.filter(file => file.purchase_line_id === line.source_purchase_order_line_id)" />
              </p>
            </template>
          </template>
          <h2>其他信息</h2>
          <dl>
            <div><dt>甲方盖章</dt><dd>
              <span v-if="autoSeal">原版 Excel 自动带章</span>
              <template v-else>
                <ElImage v-if="sheet.seal_image && imageResources.active.value" class="attachment-thumbnail" :src="imageResources.urlFor(sealImageUrl())" :preview-src-list="imageResources.urlsFor([sealImageUrl()])" fit="contain" alt="甲方盖章" />
                <span v-else>{{ sheet.seal_image ? '已上传' : '未上传' }}</span>
                <div v-if="editable" class="attachment-actions">
                  <ElUpload :auto-upload="false" :show-file-list="false" accept="image/png,image/jpeg,image/gif,image/webp" :disabled="busy || pendingDisplayChanges" @change="(file: UploadFile) => runAction(() => uploadSealImage(file))">
                    <ElButton link type="primary" :disabled="busy || pendingDisplayChanges">{{ sheet.seal_image ? '替换盖章' : '上传盖章' }}</ElButton>
                  </ElUpload>
                  <ElButton v-if="sheet.seal_image" link type="danger" :disabled="busy || pendingDisplayChanges" @click="runAction(removeSealImage)">移除盖章</ElButton>
                </div>
              </template>
            </dd></div>
            <div v-if="!autoSeal && content.show_image !== false && representativeImageLine"><dt>产品图片</dt><dd>
              <ElImage v-if="hasRepresentativeImage && imageResources.active.value" class="attachment-thumbnail" :src="imageResources.urlFor(lineImageUrl(representativeImageLine.source_purchase_order_line_id))" :preview-src-list="imageResources.urlsFor([lineImageUrl(representativeImageLine.source_purchase_order_line_id)])" fit="contain" alt="产品图片" />
              <span v-else>{{ hasRepresentativeImage ? '已上传' : '未上传' }}</span>
              <div v-if="editable" class="attachment-actions">
                <ElUpload :auto-upload="false" :show-file-list="false" accept="image/png,image/jpeg,image/gif,image/webp" :disabled="busy || pendingDisplayChanges" @change="(file: UploadFile) => runAction(() => uploadLineImage(file))">
                  <ElButton link type="primary" :disabled="busy || pendingDisplayChanges">{{ hasRepresentativeImage ? '替换图片' : '上传图片' }}</ElButton>
                </ElUpload>
                <ElButton v-if="hasRepresentativeImage" link type="danger" :disabled="busy || pendingDisplayChanges" @click="runAction(removeLineImage)">移除图片</ElButton>
              </div>
            </dd></div>
          </dl>
        </div>
        <div class="panel-actions">
          <ElButton :icon="Download" :disabled="busy || pendingDisplayChanges" @click="runAction(downloadXlsx)">导出 Excel</ElButton>
          <ElButton v-if="isPublished" type="primary" :disabled="busy || !canNewVersion" @click="runAction(newVersion)">创建新版本</ElButton>
          <ElButton v-else type="primary" :icon="VideoPlay" :disabled="busy || pendingDisplayChanges || !canPublish" @click="runAction(publish)">发布</ElButton>
          <template v-if="editable">
            <ElButton type="primary" data-testid="sheet-display-save" :disabled="busy || !pendingDisplayChanges || displayConflict" @click="runAction(saveDisplay)">保存</ElButton>
            <ElButton data-testid="sheet-display-cancel" :disabled="busy || !pendingDisplayChanges" @click="runAction(cancelDisplay)">取消</ElButton>
          </template>
        </div>
        <ElButton v-if="editable && selectedSavedCell && originalPreview && !previewError" class="restore-cell" data-testid="sheet-display-restore"
          link size="small" type="primary" :disabled="busy" :title="restoredCells.has(selectedCell) ? undefined : `恢复 ${selectedCell} 的原始内容或公式，保存后生效`" @click="toggleCellRestore">
          {{ restoredCells.has(selectedCell) ? '撤销还原' : '恢复此格原值' }}
        </ElButton>
      </aside>

      <main class="canvas-area">
        <ElAlert v-if="displayError" :title="displayError" type="error" :closable="false" show-icon />
        <div class="preview-content" :aria-busy="previewLoading">
          <div v-if="previewError" class="preview-error" role="alert">{{ previewError }}<ElButton :disabled="previewLoading" @click="refreshOriginalPreview()">重试</ElButton></div>
          <PurchaseSheetOriginalPreview v-else-if="originalPreview" :preview="originalPreview" :changes="editable ? cellChanges : null" :disabled="busy || previewLoading"
            :restored-cells="restoredCells" :selected-cell="selectedCell" @edit="changeCell" @select-cell="selectedCell = $event" />
          <p v-else>正在加载采购表…</p>
        </div>
      </main>
    </div>

    <PurchaseSheetPublishConfirm v-if="sheet" v-model="publishVisible" :sheet-number="sheet.sheet_number"
      :version="sheet.version_number" :supplier-name="sheet.supplier_name_snapshot" :template-name="sheet.template_name"
      :amount="money(sheet.total_amount)" :line-count="sheet.content_snapshot.lines.length" :has-seal="!!sheet.seal_image" :auto-seal="autoSeal"
      :publishing="publishing" :error="publishError" :blocked="publishBlocked" @confirm="confirmPublish" />
  </section>
</template>

<style scoped lang="scss">
@use '@/styles/crm/tokens' as crm;
@use '@/styles/theme/detail' as detail;
.editor-page { box-sizing: border-box; height: 100%; min-width: 0; min-height: 0; overflow: hidden; padding: 0; display: flex; flex-direction: column; color: crm.$crm-text-primary; background: transparent; font: 16px/24px crm.$crm-font-body; --el-color-primary: #{crm.$crm-primary}; --el-border-color: #{crm.$crm-border-default}; --el-fill-color-blank: #{crm.$crm-color-surface}; --el-text-color-regular: #{crm.$crm-text-primary}; --el-text-color-placeholder: #{crm.$crm-text-muted}; --el-border-radius-base: 4px; }
.editor-page > :is(.editor-layout, .load-error) { min-width: 0; }

.load-error { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 20px; background: crm.$crm-danger-soft; color: crm.$crm-danger; }
.editor-layout { min-height: 0; flex: 1; display: grid; grid-template-columns: 300px minmax(0,1fr); gap: 14px; }
.canvas-area { @include detail.surface; min-height: 0; overflow: auto; scrollbar-gutter: stable; }
.panel-back-button { width: 32px; height: 32px; min-height: 32px; padding: 0; margin: 0; color: crm.$crm-text-secondary; }
// 保留原12px尺寸，颜色交由全局WebKit伪元素规则提供。
@supports selector(::-webkit-scrollbar) {
  .canvas-area { scrollbar-color: auto; }
}
.canvas-area::-webkit-scrollbar { width: 12px; height: 12px; }
.canvas-area::-webkit-scrollbar-thumb { border: 2px solid transparent; border-radius: 6px; background-clip: padding-box; }
.panel-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-top: 10px; }
.panel-actions :deep(.el-button) { width: 100%; height: 32px; min-height: 32px; margin: 0; padding: 0 10px; }
.panel-actions :deep(.el-icon) { margin-right: 6px; }
.canvas-area { padding: 12px 0 32px; }
.restore-cell { align-self: flex-start; }
.preview-error { padding: 16px; color: var(--el-color-danger); }
.preview-error .el-button { margin-left: 8px; }
.published-notice { flex: 0 0 52px; box-sizing: border-box; display: flex; align-items: center; gap: 18px; padding: 0 24px; margin-bottom: 14px; border-radius: 6px; background: crm.$crm-success-soft; color: crm.$crm-text-secondary; }
.published-notice img { width: 22px; height: 24px; flex: none; }
.published-notice strong { font-size: 20px; color: crm.$crm-success; }
.is-published .editor-layout { grid-template-columns: 422px minmax(0,1fr); gap: 11px; }
.published-info { box-sizing: border-box; min-height: 0; overflow: auto; padding: 16px; display: flex; flex-direction: column; gap: 12px; @include detail.surface; font-size: 14px; line-height: 22px; overflow-wrap: anywhere; scrollbar-width: thin; scrollbar-color: var(--erp-scrollbar-thumb) var(--erp-scrollbar-track); }
.published-info > * { flex: none; }
.published-info > .panel-back-button { align-self: flex-start; }
.published-info h2 { margin: 0; font-size: 16px; line-height: 24px; }
.published-info dl { margin: 0; }
.published-info dl > div { display: grid; grid-template-columns: 112px minmax(0,1fr); min-height: 30px; align-items: center; }
.published-info dt { color: crm.$crm-text-secondary; }
.published-info dd { margin: 0; min-width: 0; }
.published-info .published-status { color: crm.$crm-success; }
.published-info .published-amount { font-size: 14px; }
.published-info .panel-actions { margin-top: 12px; }
.published-parties { display: flex; flex-direction: column; gap: 8px; border-top: 1px solid crm.$crm-border-default; padding-top: 12px; }
.published-parties p { margin: 0; color: crm.$crm-text-secondary; }
.published-other { border-top: 1px solid crm.$crm-border-default; padding-top: 12px; }
.published-other h2 { margin-bottom: 8px; }
.published-other dl > div { align-items: start; }
.attachment-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.attachment-thumbnail { width: 84px; height: 44px; vertical-align: middle; }
.is-published .canvas-area { padding: 11px 0 32px; }
</style>
