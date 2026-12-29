<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue';
import { useRouter } from 'vue-router';
import { Guide, Refresh } from '@element-plus/icons-vue';
import { useGuideSwitch } from '@/components/guide/guide-start';
import type { StatusTone } from '@/components/list/status-tone';
import DetailHeader from '@/components/page/detail-header.vue';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { provideInboundForm } from './form-context';
import BatchSettings from './modules/batch-settings.vue';
import LineTables from './modules/line-tables.vue';
import { useInboundForm } from './use-inbound-form';

/** 点了引导才加载 */
const ReceivingGuide = defineAsyncComponent(() => import('./receiving-guide.vue'));

const router = useRouter();
const inbound = useInboundForm();
provideInboundForm(inbound);
const {
  isDirect,
  isSample,
  mode,
  canReceive,
  directDetails,
  selectedOrder,
  materialSectionLabel,
  loading,
  submitting,
  loadError,
  rows,
  form,
  receiptCreated,
  locked,
  selectedRows,
  materialTables,
  zoneReadyCount,
  unfinishedCount,
  readyToSubmit,
  allSelected,
  selection,
  pick,
  movedPlaces,
  undoMove,
  loadBase,
  saveDraft,
  submitReceiving
} = inbound;
const { panelOpen, floor, otherFloors } = pick;
/** 只看一层时说清楚，免得以为别的料没了 */
const lineNote = computed(() => {
  const total = `共 ${rows.value.length} 项`;
  if (!floor.value) return total;
  const rest = otherFloors.value.map(item => `${item.name}还有 ${item.waiting} 样待收`);
  return [`只看${floor.value}，${total}`, ...rest].join('，');
});

const texts = {
  DIRECT: {
    selected: '已勾选',
    quantity: '没勾的不入库',
    waiting: '待收货',
    done: '已入库 · 待质检',
    submit: '提交收货'
  },
  SAMPLE: {
    selected: '全部',
    quantity: '按采购剩余数量全部入库',
    waiting: '待收货',
    done: '已入库',
    submit: '全部入库'
  },
  ORDER: {
    selected: '已勾选',
    quantity: '到货数量按采购剩余数量带入',
    waiting: '待收货',
    done: '已入库 · 待质检',
    submit: '提交收货'
  }
};
const text = computed(() => texts[mode.value]);
const effect = computed(() =>
  isSample.value
    ? '确认剩余采购材料已全部到齐后，按剩余采购量全部入库，无需品质确认。'
    : '提交收货后按实收计入可用库存并生成待核价应付，入库单显示「已入库 · 待质检」。'
);

const status = computed<{ label: string; tone: StatusTone } | undefined>(() => {
  if (!directDetails.value && !selectedOrder.value) return undefined;
  if (receiptCreated.value) return { label: text.value.done, tone: isSample.value ? 'done' : 'active' };
  // 这张任务单以前到过货，和列表上的说法保持一致
  if (directDetails.value?.inbounds.length) return { label: '部分到货', tone: 'active' };
  return { label: text.value.waiting, tone: 'waiting' };
});
const facts = computed(() => {
  if (directDetails.value) {
    const { task_number: taskNumber, order_number: orderNumber } = directDetails.value;
    const order = orderNumber ? [{ label: '销售单号', value: orderNumber }] : [];
    return [{ label: '生产任务单号', value: taskNumber }, ...order];
  }
  const order = selectedOrder.value;
  if (!order) return [];
  const source = isSample.value ? order.source_number : order.production_task_number;
  const batch = order.batch_number ? [{ label: '采购批次', value: `第 ${order.batch_number} 批` }] : [];
  return [
    { label: isSample.value ? '打样单号' : '生产任务单号', value: source || '—' },
    { label: '采购单号', value: order.order_number },
    ...batch
  ];
});

const { guiding, closeGuide } = useGuideSwitch(() => canReceive.value);
const backToList = () => router.push({ name: 'purchase-inbounds' });
</script>

<template>
  <section v-if="!canReceive" class="h-full flex-col-center gap-12px">
    <h1 class="text-20px font-600">无权进行采购入库</h1>
    <p class="text-secondary">请联系管理员开通采购入库权限。</p>
  </section>
  <section v-else class="h-full min-h-0 flex-col" data-testid="material-purchase-inbound-page">
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <DetailHeader class="shrink-0" :title="`${materialSectionLabel}采购入库`" :status="status" :facts="facts">
        <template #actions>
          <ElButton v-if="!guiding" :icon="Guide" :disabled="locked" @click="guiding = true">教我填</ElButton>
          <ElButton :icon="Refresh" :loading="loading" :disabled="locked" @click="loadBase">刷新</ElButton>
        </template>
      </DetailHeader>
      <ElAlert v-if="loadError" class="shrink-0" type="error" :title="loadError" :closable="false" show-icon />
      <details v-if="directDetails?.warnings?.length" class="bom-warnings" :open="!rows.length">
        <summary>有 {{ directDetails.warnings.length }} 条 BOM 明细暂时不能入库，点击查看原因</summary>
        <div v-for="(warning, index) in directDetails.warnings" :key="index">{{ warning }}</div>
      </details>

      <PagePanel class="lines-panel" :title="isDirect ? '入库明细' : '采购明细'" :note="lineNote" flush>
        <template #actions>
          <ElButton
            v-if="isDirect"
            type="primary"
            plain
            data-testid="pick-material"
            :disabled="locked || panelOpen"
            @click="panelOpen = true"
          >
            选择材料
          </ElButton>
          <ElCheckbox
            v-if="materialTables.length > 1"
            v-model="allSelected"
            :indeterminate="selection(rows).some"
            :disabled="locked || isSample"
          >
            全选物料
          </ElCheckbox>
        </template>
        <BatchSettings />
        <div v-for="moved in movedPlaces" :key="moved.line.id" class="moved-place" role="status">
          <span>「{{ moved.name }}」已转到{{ moved.label }}，以后在那边收。</span>
          <ElButton link type="primary" :disabled="locked" @click="undoMove(moved)">改回来</ElButton>
        </div>
        <LineTables />
        <footer
          class="flex flex-wrap items-center gap-x-24px gap-y-4px border-t-1 border-line border-solid px-16px py-10px"
        >
          <span>{{ text.selected }} {{ selectedRows.length }} 项</span>
          <span class="text-secondary">{{ text.quantity }}</span>
          <strong
            class="ml-auto font-500"
            :class="zoneReadyCount === selectedRows.length && selectedRows.length ? 'text-success' : 'text-warning'"
          >
            {{
              selectedRows.length > 100
                ? '每批最多提交 100 项'
                : `${isDirect ? '存放位置' : '库区'}完成 ${zoneReadyCount}/${selectedRows.length}`
            }}
          </strong>
          <span v-if="unfinishedCount" class="text-warning">还有 {{ unfinishedCount }} 项待完善</span>
        </footer>
      </PagePanel>
    </div>

    <FormActions
      class="submit-bar"
      :submit-text="text.submit"
      :submitting="submitting"
      :disabled="!readyToSubmit"
      @submit="submitReceiving"
      @cancel="backToList"
    >
      <p class="receiving-notice mr-auto min-w-0 text-secondary">{{ effect }}</p>
      <ElInput
        v-model="form.remark"
        class="w-240px!"
        aria-label="本批次备注"
        placeholder="本批次备注（可选）"
        :maxlength="3000"
        :disabled="locked"
      />
      <ElButton :disabled="locked || !rows.length" @click="saveDraft">保存草稿</ElButton>
    </FormActions>
    <ReceivingGuide v-if="guiding" :form="inbound" :submit-text="text.submit" @close="closeGuide" />
  </section>
</template>

<style scoped lang="scss">
// 明细往下占满到提交栏，料多时在表格里滚动；窗口太矮时整页滚动
.lines-panel {
  display: flex;
  min-height: 440px;
  flex: 1 1 0;
  flex-direction: column;

  > :deep(div) {
    display: flex;
    min-height: 0;
    flex: 1;
    flex-direction: column;
  }
}

.moved-place {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 16px;
  border-top: 1px solid var(--erp-color-warning-border);
  color: var(--erp-color-text-primary);
  background: var(--erp-color-warning-soft);
}

.bom-warnings {
  flex: none;
  padding: 10px 16px;
  border: 1px solid var(--erp-color-warning-border);
  border-radius: var(--erp-radius-surface);
  color: var(--erp-color-warning);
  background: var(--erp-color-warning-soft);

  summary {
    cursor: pointer;
    font-weight: 500;
  }

  div {
    margin-top: 6px;
    color: var(--erp-color-text-primary);
  }
}
</style>
