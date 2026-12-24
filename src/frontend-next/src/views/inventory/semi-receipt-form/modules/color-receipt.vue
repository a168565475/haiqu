<script setup lang="ts">
import { defineAsyncComponent, ref } from 'vue';
import type { SelectInstance } from 'element-plus';
import { Guide, Refresh } from '@element-plus/icons-vue';
import { receiptLineUnit as lineUnit, receiptQuantityError as quantityError } from '@/composables/useSemiReceiptColors';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import CutPiecePicker from '@/components/common/CutPiecePicker.vue';
import MetalReceiptTable from '@/components/inventory/MetalReceiptTable.vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import ReceiptQuantityInput from '@/components/inventory/ReceiptQuantityInput.vue';
import ReceiptSetInput from '@/components/inventory/ReceiptSetInput.vue';
import SewingColorQuantities from '@/components/workshop/SewingColorQuantities.vue';
import FactList from '@/components/page/fact-list.vue';
import PageState from '@/components/page/page-state.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useGuideSwitch } from '@/views/workshop/guide/guide-start';
import DirectReceiptZoneFields from '../../DirectReceiptZoneFields.vue';
import { lineSpecification, number, remainingTitle } from '../color-receipt-view';
import { useColorReceipt } from '../use-color-receipt';
import type { ColorReceiptProps } from '../use-color-receipt';
import '../receipt-form.scss';

/** 点了引导才加载 */
const ReceiptGuide = defineAsyncComponent(() => import('../receipt-guide.vue'));

const props = defineProps<ColorReceiptProps>();
const { guiding, closeGuide } = useGuideSwitch(() => !props.warehouseDirect);
const colorSelect = ref<SelectInstance>();
const colorInput = ref<InstanceType<typeof SewingColorQuantities>>();

const receiptForm = useColorReceipt(props, { colorSelect, colorInput });
const {
  router,
  title,
  isCutting,
  categoryLabel,
  loading,
  saving,
  error,
  previewReady,
  receiptDate,
  pending,
  cache,
  ids,
  picking,
  changed,
  drafts,
  preview,
  multi,
  filled,
  invalidDraft,
  entryLines,
  sewingZone,
  sharedPlacement,
  sewingZones,
  remarkId,
  remark,
  colorOptions,
  colors,
  orderCounts,
  units,
  counts,
  disabledIds,
  invalidColor,
  firstQuantity,
  owned,
  storageBlocked,
  locked,
  pieceDraft,
  canPickPieces,
  pieceGroups,
  pickedPieceCount,
  openPieces,
  togglePiece,
  applyPieces,
  changeCounts,
  quantityTotal,
  info,
  columns,
  resetQuantities,
  load,
  applyColors,
  pickColors,
  submit
} = receiptForm;

function emptyText() {
  if (!ids.value.length) return '请先选择颜色';
  if (!preview.value) return '';
  if (canPickPieces.value) return '请选择本次入库的裁片';
  return isCutting ? '暂无可入库裁片' : '暂无可入库部位';
}

function submitText() {
  if (pending.value) return '核对本次提交';
  return props.warehouseDirect ? '确认入库' : '提交待入库';
}

function submitDisabled() {
  if (pieceDraft.value || changed.value || storageBlocked.value || !owned.isCurrent()) return true;
  if (loading.value || saving.value) return true;
  return !pending.value && (!previewReady.value || !filled.value.length || Boolean(invalidDraft.value));
}

/* 模板里的 workspace 由 useReceiptSets 用 useTemplateRef 读取，本文件不直接用到 */
/* eslint-disable vue/no-unused-refs */
</script>

<template>
  <section v-loading="loading" class="semi-receipt-form h-full flex-col">
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <header class="flex-y-center shrink-0 gap-12px">
        <h1 class="text-20px font-600 leading-28px">{{ title }}</h1>
        <StatusTag tone="neutral" :label="`厂内${categoryLabel}`" />
        <ElButton v-if="!warehouseDirect && !guiding" class="ml-auto" :icon="Guide" @click="guiding = true">
          教我填
        </ElButton>
        <ElButton
          :class="{ 'ml-auto': warehouseDirect || guiding }"
          :disabled="saving"
          @click="router.push({ name: 'semi-receipt-records' })"
        >
          入库记录
        </ElButton>
      </header>
      <ElAlert v-if="error" class="shrink-0" :title="error" type="error" :closable="false" show-icon />

      <template v-if="preview || choices?.length">
        <section
          class="d1-context shrink-0 border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px"
          aria-label="生产任务"
        >
          <FactList class="grid-cols-3 grid! gap-x-24px!" :facts="info" :label-width="84" />
        </section>

        <section
          ref="workspace"
          class="d1-workspace min-h-0 flex-col flex-1 gap-12px border-1 border-line rounded-8px border-solid bg-surface p-16px"
          aria-label="入库明细"
        >
          <div class="d1-fields">
            <div
              class="flex flex-wrap items-center gap-8px"
              @keydown.down.enter="focusTableInputBelow($event, '.d1-set-input input', firstQuantity)"
            >
              <label v-if="choices?.length" class="form-field required">
                <span>颜色</span>
                <ElSelect
                  ref="colorSelect"
                  :model-value="picking"
                  multiple
                  collapse-tags
                  collapse-tags-tooltip
                  filterable
                  :reserve-keyword="false"
                  default-first-option
                  aria-label="入库颜色"
                  placeholder="请选择颜色"
                  :disabled="choices.length === 1 || locked || !!pieceDraft"
                  @change="pickColors"
                  @visible-change="!$event && applyColors()"
                >
                  <ElOption v-for="option in colorOptions" :key="option.id" :value="option.id" :label="option.name">
                    <span class="flex items-center justify-between gap-12px">
                      <span class="ellipsis-text">{{ option.label }}</span>
                      <small v-if="cache.get(option.id)?.invalid" class="text-danger">待修改</small>
                      <small v-else-if="cache.get(option.id)?.entry.lines.length" class="text-secondary">已填写</small>
                    </span>
                  </ElOption>
                  <template #footer>
                    <ElButton type="primary" link @click="colorSelect?.toggleMenu()">完成选择</ElButton>
                  </template>
                </ElSelect>
              </label>
              <SewingColorQuantities
                v-if="multi && drafts.length === ids.length"
                ref="colorInput"
                :group="isCutting ? '裁片入库' : '车缝入库'"
                :colors="colors"
                :units="units"
                :order-counts="orderCounts"
                :model-value="counts"
                :disabled="!previewReady || locked || !!pieceDraft || changed"
                :disabled-ids="disabledIds"
                @update:model-value="changeCounts"
              />
              <ReceiptSetInput
                v-else
                :model-value="drafts[0]?.setCount || ''"
                :error="drafts[0]?.setError || ''"
                :disabled="!drafts[0]?.canFillSets || !previewReady || locked || !!pieceDraft || changed"
                @update:model-value="drafts[0]?.changeSets($event)"
              />
            </div>
            <label class="form-field required">
              <span>收货日期</span>
              <ElDatePicker
                v-model="receiptDate"
                type="date"
                value-format="YYYY-MM-DD"
                format="YYYY-MM-DD"
                aria-label="收货日期"
                :disabled="!preview || locked"
              />
            </label>
            <label class="form-field">
              <span>入库人</span>
              <ElInput :model-value="preview?.actor" disabled aria-label="入库人" />
            </label>
            <DirectReceiptZoneFields
              v-if="sharedPlacement && drafts.length"
              v-model="sewingZone"
              :zones="sewingZones"
              :disabled="locked || changed"
            />
            <template v-else-if="warehouseDirect">
              <div v-for="draft in drafts" :key="draft.id" class="flex flex-wrap items-center gap-x-24px gap-y-8px">
                <strong v-if="multi" class="max-w-150px ellipsis-text font-500" :title="colors.get(draft.id)">
                  {{ colors.get(draft.id) }}
                </strong>
                <DirectReceiptZoneFields v-model="draft.zoneId" :zones="draft.preview.zones" :disabled="locked" />
              </div>
            </template>
            <div class="d1-actions ml-auto flex gap-8px">
              <ElButton
                v-if="isCutting"
                type="primary"
                plain
                data-testid="pick-pieces"
                :disabled="!canPickPieces || !!pieceDraft || changed"
                @click="openPieces"
              >
                选择裁片
              </ElButton>
              <ElButton
                class="d1-refresh"
                :icon="Refresh"
                :disabled="!ids.length || locked || !!pieceDraft || changed"
                @click="load()"
              >
                刷新
              </ElButton>
            </div>
          </div>

          <div class="d1-entry">
            <CutPiecePicker
              v-if="pieceDraft && canPickPieces"
              title="选择裁片"
              :summary="`已选 ${pickedPieceCount} 项`"
              :product-count="ids.length"
              :groups="pieceGroups"
              auto-focus
              @toggle="togglePiece"
              @cancel="pieceDraft = null"
              @confirm="applyPieces"
            />
            <MetalReceiptTable
              :columns="columns"
              :rows="entryLines"
              :inert="pieceDraft ? true : undefined"
              row-key="rowKey"
              class="d1-lines"
              :empty="emptyText()"
              @keydown.down.enter="focusTableInputBelow"
            >
              <template #cell-productColor="{ row }">
                <span class="cell-text" :title="colors.get(row.productId)">{{ colors.get(row.productId) }}</span>
              </template>
              <template #cell-part="{ row }">
                <ProcessingMaterialDetails :materials="row">
                  <strong class="cell-text" :title="row.attributes.part_name">{{ row.attributes.part_name }}</strong>
                </ProcessingMaterialDetails>
              </template>
              <template #cell-material="{ row }">
                <span class="cell-text" :title="row.attributes.material">{{ row.attributes.material || '—' }}</span>
              </template>
              <template #cell-specification="{ row }">
                <span class="cell-text" :title="row.attributes.specification">{{ lineSpecification(row) }}</span>
              </template>
              <template #cell-color="{ row }">
                <span class="cell-text" :title="row.attributes.color">{{ row.attributes.color || '—' }}</span>
              </template>
              <template #cell-unit="{ row }">{{ lineUnit(row) }}</template>
              <template #cell-usage="{ row }">{{ row.usage ? number(row.usage) : '—' }}</template>
              <template #cell-required="{ row }">{{ number(row.required) }}</template>
              <template #cell-received="{ row }">{{ number(row.received) }}</template>
              <template #cell-can_receive="{ row }">
                <strong :class="Number(row.can_receive) > 0 ? 'brand' : 'muted'" :title="remainingTitle(row)">
                  {{ number(row.can_receive) }}
                </strong>
              </template>
              <template #cell-quantity="{ row }">
                <ReceiptQuantityInput
                  v-model="row.quantity"
                  type="number"
                  :min="0"
                  step="1"
                  :max="row.can_receive"
                  :aria-label="`${multi ? colors.get(row.productId) : ''}${row.attributes.part_name}本次入库`"
                  :error="pending ? '' : quantityError(row)"
                  :placeholder="Number(row.can_receive) ? '填写数量' : '暂无可入数量'"
                  :disabled="locked || changed || Number(row.can_receive) <= 0"
                >
                  <template #suffix>
                    <span class="d1-unit">{{ lineUnit(row) }}</span>
                  </template>
                </ReceiptQuantityInput>
              </template>
            </MetalReceiptTable>
          </div>
        </section>
      </template>
      <PageState
        v-else
        :loading="loading"
        :error="loading ? '' : error || '入库资料读取失败，请重试'"
        error-title="入库资料读取失败"
        @retry="load()"
      />
    </div>

    <footer
      class="footer-bar flex-y-center shrink-0 flex-wrap gap-12px border-t-1 border-line border-solid bg-surface px-16px py-8px"
    >
      <div class="mr-auto">
        <template v-if="pending?.payload.other_products?.length">
          待核对 {{ 1 + pending.payload.other_products.length }} 款色
        </template>
        <template v-else>
          本次入库
          <strong class="text-18px font-600">{{ quantityTotal }}</strong>
          <span v-if="choices && choices.length > 1" class="muted">
            · 已填 {{ filled.length }} / {{ ids.length || choices.length }} 款色
          </span>
          <span v-else class="muted">
            · {{ filled[0]?.entry.lines.length || 0 }} 种{{ isCutting ? '裁片' : '部位' }}
          </span>
        </template>
        <small v-if="sharedPlacement && previewReady && drafts.length && !sewingZones.length" class="block text-danger">
          所选颜色没有共同可用的库区
        </small>
        <small
          v-else-if="warehouseDirect && invalidDraft?.entry.lines.length && !invalidDraft.entry.zone_id"
          class="block text-danger"
        >
          {{ sharedPlacement ? '' : invalidColor }} 请选择入库仓库和库区
        </small>
        <small v-else-if="multi && invalidColor" class="block text-danger">{{ invalidColor }} 待修改</small>
        <small v-else-if="warehouseDirect" class="muted block">
          {{ sharedPlacement ? '本次统一入所选库区' : '确认后按各款色所选库区入库' }}
        </small>
        <small v-else class="muted block">提交后由仓库分配库区并确认入库</small>
      </div>
      <ElSelect v-if="multi" v-model="remarkId" class="w-120px!" aria-label="备注颜色" :disabled="locked">
        <ElOption v-for="[id, label] in colors" :key="id" :value="id" :label="label" />
      </ElSelect>
      <ElInput
        v-if="preview || choices?.length"
        v-model="remark"
        class="w-300px!"
        aria-label="入库备注"
        type="textarea"
        :rows="2"
        maxlength="2000"
        resize="none"
        placeholder="入库备注（选填）"
        :disabled="!preview || locked"
      />
      <div class="footer-actions flex gap-8px">
        <ElButton :disabled="saving" @click="router.back()">返回</ElButton>
        <ElButton :disabled="locked || !preview || !!pieceDraft || changed" @click="resetQuantities">重填</ElButton>
        <ElButton type="primary" :loading="saving" :disabled="submitDisabled()" @click="submit">
          {{ submitText() }}
        </ElButton>
      </div>
    </footer>
    <ReceiptGuide v-if="guiding" :color="receiptForm" @close="closeGuide" />
  </section>
</template>
