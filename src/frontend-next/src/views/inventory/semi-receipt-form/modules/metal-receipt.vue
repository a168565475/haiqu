<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue';
import { Guide, Refresh } from '@element-plus/icons-vue';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import MetalReceiptTable from '@/components/inventory/MetalReceiptTable.vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import ReceiptQuantityInput from '@/components/inventory/ReceiptQuantityInput.vue';
import ReceiptSetInput from '@/components/inventory/ReceiptSetInput.vue';
import FactList from '@/components/page/fact-list.vue';
import PageState from '@/components/page/page-state.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useGuideSwitch } from '@/views/workshop/guide/guide-start';
import DirectReceiptZoneFields from '../../DirectReceiptZoneFields.vue';
import { capacity, format, missingReason } from '../metal-receipt-view';
import type { ReceiptRow } from '../metal-receipt-view';
import { useMetalReceipt } from '../use-metal-receipt';
import MetalBasisDialog from './metal-basis-dialog.vue';
import '../receipt-form.scss';

/** 点了引导才加载 */
const ReceiptGuide = defineAsyncComponent(() => import('../receipt-guide.vue'));

const props = defineProps<{ warehouseDirect?: boolean }>();
const { guiding, closeGuide } = useGuideSwitch(() => !props.warehouseDirect);
const receiptForm = useMetalReceipt(props);
const {
  router,
  wholeTask,
  owned,
  preview,
  rows,
  loading,
  saving,
  error,
  forbidden,
  storageError,
  receiptDate,
  remark,
  zoneId,
  zone,
  pending,
  dialog,
  selectedPart,
  canReceive,
  pageBlockers,
  futureBlockers,
  processingUnavailable,
  formLocked,
  showForm,
  entered,
  total,
  info,
  usageUnit,
  setCount,
  setError,
  canFillSets,
  changeSets,
  overLimit,
  hasExcess,
  columns,
  confirmColumns,
  rowDisabled,
  validQuantity,
  openBasis,
  confirmReceipt,
  reset,
  closeDialog,
  load,
  save
} = receiptForm;

const warnings = computed(() => {
  const blockers = futureBlockers.value.length ? futureBlockers.value : pageBlockers.value;
  return [
    ...(blockers.length ? [blockers.join('；')] : []),
    ...processingUnavailable.value,
    ...(pending.value ? ['提交结果尚未确认，请点击“核对本次提交”，避免重复入库。'] : [])
  ];
});
const confirmFacts = computed(() => [
  { label: '收货日期', value: receiptDate.value },
  { label: '生产任务单号', value: preview.value?.production_order },
  { label: '产品', value: preview.value?.product },
  { label: '加工状态', value: '未喷塑' }
]);
const submitText = computed(() => {
  if (pending.value) return '核对本次提交';
  return props.warehouseDirect ? '确认入库' : '提交待入库';
});
const submitDisabled = computed(() => {
  if (!owned.isCurrent() || storageError.value || saving.value || !canReceive.value) return true;
  return !pending.value && (formLocked.value || Boolean(setError.value) || hasExcess.value);
});

function placeholder(row: ReceiptRow) {
  if (!row.metal_processing.basis_ready) return '依据不完整';
  if (!capacity(row)) return '暂无可入';
  return setCount.value && !row.usage ? '请手填数量' : '填写数量';
}

/* 模板里的 workspace 由 useReceiptSets 用 useTemplateRef 读取，本文件不直接用到 */
/* eslint-disable vue/no-unused-refs */
</script>

<template>
  <section class="semi-receipt-form h-full flex-col">
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <header class="flex-y-center shrink-0 gap-12px">
        <h1 class="text-20px font-600 leading-28px">{{ warehouseDirect ? '金工直接入库' : '半成品入库' }}</h1>
        <StatusTag tone="neutral" label="厂内金工" />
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
      <ElAlert
        v-for="reason in warnings"
        :key="reason"
        class="shrink-0"
        type="warning"
        :closable="false"
        show-icon
        :title="reason"
      />
      <ElAlert
        v-if="error && (preview || storageError)"
        class="shrink-0"
        type="error"
        :closable="false"
        show-icon
        :title="error"
      >
        <ElButton v-if="!pending && !storageError" link type="primary" @click="load(true)">重新加载</ElButton>
      </ElAlert>

      <template v-if="showForm">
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
            <label class="form-field required">
              <span>收货日期</span>
              <ElDatePicker
                v-model="receiptDate"
                type="date"
                value-format="YYYY-MM-DD"
                format="YYYY-MM-DD"
                placeholder="选择日期"
                aria-label="收货日期"
                :disabled="formLocked"
              />
            </label>
            <label class="form-field">
              <span>加工状态</span>
              <ElInput model-value="未喷塑" aria-label="加工状态" disabled />
            </label>
            <DirectReceiptZoneFields
              v-if="warehouseDirect && preview"
              v-model="zoneId"
              :zones="preview.zones"
              :disabled="formLocked"
            />
            <ElButton
              class="d1-refresh ml-auto"
              :icon="Refresh"
              :disabled="saving || !!pending || loading || storageError"
              @click="load(true)"
            >
              刷新
            </ElButton>
          </div>
          <MetalReceiptTable
            :columns="columns"
            :rows="rows"
            class="d1-lines"
            empty="此金工计划暂无管材明细"
            @keydown.down.enter="focusTableInputBelow"
          >
            <template #header-quantity>
              <ReceiptSetInput
                :model-value="setCount"
                :error="setError"
                :disabled="!canFillSets || formLocked"
                @update:model-value="changeSets"
              />
            </template>
            <template #cell-part="{ row }">
              <ProcessingMaterialDetails :materials="row">
                <strong>{{ row.part }}</strong>
              </ProcessingMaterialDetails>
            </template>
            <template #cell-usage="{ row }">{{ usageUnit ? format(row.usage) : '—' }}</template>
            <template #cell-required="{ row }">{{ format(row.required) }}</template>
            <template #cell-issued="{ row }">{{ format(row.issued) }}</template>
            <template #cell-minimum="{ row }">
              <ElTooltip
                :content="row.metal_processing.basis_ready ? '点击查看必需工序和可入库数量依据' : missingReason(row)"
                placement="top"
              >
                <ElButton link type="primary" :aria-label="`${row.part}最低报工`" @click="openBasis(row)">
                  {{ row.metal_processing.basis_ready ? format(row.metal_processing.reported_minimum) : '— 查看原因' }}
                </ElButton>
              </ElTooltip>
            </template>
            <template #cell-received="{ row }">{{ format(row.received) }}</template>
            <template #cell-sent="{ row }">{{ format(row.sent) }}</template>
            <template #cell-reserved="{ row }">{{ format(row.reserved) }}</template>
            <template #cell-available="{ row }">
              <strong :class="capacity(row) > 0 ? 'brand' : 'muted'">
                {{ row.metal_processing.basis_ready ? format(capacity(row)) : '—' }}
              </strong>
            </template>
            <template #cell-quantity="{ row }">
              <ReceiptQuantityInput
                v-model="row.quantity"
                :aria-label="`${row.part}本次入库`"
                inputmode="numeric"
                :error="!pending && overLimit(row) ? `最多 ${format(capacity(row))} 支` : ''"
                :placeholder="placeholder(row)"
                :disabled="rowDisabled(row)"
                @blur="validQuantity(row)"
              >
                <template v-if="!rowDisabled(row)" #suffix><span class="d1-unit">支</span></template>
              </ReceiptQuantityInput>
            </template>
          </MetalReceiptTable>
        </section>
      </template>
      <ElEmpty
        v-else-if="!loading && (forbidden || !canReceive)"
        description="当前账号没有半成品入库权限，请联系管理员"
      />
      <ElEmpty v-else-if="storageError" :description="error" />
      <PageState
        v-else
        :loading="loading"
        :error="loading ? '' : error || '入库资料读取失败，请重试'"
        error-title="入库资料读取失败"
        @retry="load(true)"
      />
    </div>

    <footer
      class="footer-bar flex-y-center shrink-0 flex-wrap gap-12px border-t-1 border-line border-solid bg-surface px-16px py-8px"
    >
      <div class="mr-auto">
        本次入库
        <strong class="text-18px font-600">{{ showForm ? format(total) : '—' }}</strong>
        支
        <span v-if="showForm" class="muted">· {{ entered.length }} 个部位</span>
        <small class="muted block">
          {{ warehouseDirect ? '确认后按所选库区入库' : '仓库分配库区并确认后，增加未喷塑公共半成品库存' }}
        </small>
      </div>
      <ElInput
        v-if="showForm"
        v-model="remark"
        class="w-300px!"
        aria-label="入库备注"
        type="textarea"
        :rows="2"
        maxlength="2000"
        resize="none"
        placeholder="入库备注（选填）"
        :disabled="formLocked"
      />
      <div class="footer-actions flex gap-8px">
        <ElButton :disabled="saving" @click="router.back()">返回</ElButton>
        <ElButton :disabled="formLocked" @click="reset">重填</ElButton>
        <ElButton type="primary" :loading="saving" :disabled="submitDisabled" @click="confirmReceipt">
          {{ submitText }}
        </ElButton>
      </div>
    </footer>

    <MetalBasisDialog
      :model-value="dialog === 'basis'"
      :row="selectedPart"
      :whole-task="wholeTask"
      @update:model-value="closeDialog"
    />
    <AppWindowDialog
      :model-value="dialog === 'confirm'"
      :title="warehouseDirect ? '确认金工入库' : '确认提交半成品入库申请'"
      :width="1000"
      :show-close="!saving"
      :close-on-click-modal="!saving"
      :close-on-press-escape="!saving"
      @update:model-value="closeDialog"
    >
      <div class="semi-receipt-dialog flex-col gap-12px">
        <FactList class="grid-cols-2 grid! gap-x-24px!" :facts="confirmFacts" :label-width="84" />
        <MetalReceiptTable :columns="confirmColumns" :rows="entered" class="d1-confirm-lines">
          <template #cell-part="{ row }">
            <ProcessingMaterialDetails :materials="row">
              <strong>{{ row.part }}</strong>
            </ProcessingMaterialDetails>
          </template>
          <template #cell-available="{ row }">{{ format(capacity(row)) }}</template>
          <template #cell-quantity="{ row }">
            <strong class="brand">{{ format(row.quantity) }}</strong>
          </template>
        </MetalReceiptTable>
        <p v-if="remark" class="break-words">
          <span class="muted">入库备注：</span>
          {{ remark }}
        </p>
        <div>
          本次入库
          <strong class="brand text-18px font-600">{{ format(total) }}</strong>
          支 · {{ entered.length }} 个部位
        </div>
        <p v-if="warehouseDirect" class="muted">入库位置 {{ zone?.warehouse }} / {{ zone?.name }}</p>
        <p v-else class="muted">仓库分配库区并确认后，增加未喷塑公共半成品库存。</p>
      </div>
      <template #footer>
        <ElButton :disabled="saving" @click="dialog = ''">返回修改</ElButton>
        <ElButton type="primary" :loading="saving" data-testid="confirm-receipt" @click="save">
          {{ warehouseDirect ? '确认入库' : '提交申请' }}
        </ElButton>
      </template>
    </AppWindowDialog>
    <ReceiptGuide v-if="guiding" :metal="receiptForm" @close="closeGuide" />
  </section>
</template>
