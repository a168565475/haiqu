<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue';
import { Guide, Refresh } from '@element-plus/icons-vue';
import { useGuideSwitch } from '@/components/guide/guide-start';
import DetailHeader from '@/components/page/detail-header.vue';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { MaterialInbound } from '@/types/inventory';
import QualityTable from './modules/quality-table.vue';
import { useQualityForm } from './use-quality-form';

/** 点了引导才加载 */
const QualityGuide = defineAsyncComponent(() => import('./quality-guide.vue'));

const quality = useQualityForm();
const { canConfirm, recordId, batches, selectedBatchId, batch, rows, bulk, bulkUnit, loading } = quality;
const { confirming, loadError, locked, materialTables, selectedRows, allSelected, setSelected } = quality;
const { completeCount, returnCount, allComplete, canSubmit, loadBatches, selectBatch, applyBulk } = quality;
const { saveDraft, openReceiptRecords, confirmInbound } = quality;

const qualityDate = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date());

const facts = computed(() => {
  const current = batch.value;
  if (!current) return [];
  const task = current.lines.find(line => line.production_task_number_snapshot)?.production_task_number_snapshot;
  const taskFact = task ? [{ label: '生产任务单号', value: task }] : [];
  return [
    ...(current.sample_number ? [{ label: '打样单号', value: current.sample_number }] : taskFact),
    { label: '入库单号', value: current.inbound_number },
    { label: '采购单号', value: current.purchase_order_number || '—' },
    { label: '质检日期', value: qualityDate }
  ];
});
const status = computed(() => (batch.value ? { label: '待质检', tone: 'waiting' as const } : undefined));
const progress = computed(() =>
  allComplete.value
    ? `全部 ${rows.value.length} 项填写完整`
    : `已完成 ${completeCount.value} / ${rows.value.length} 项，请检查退货数量`
);
const emptyText = computed(() => loadError.value || (loading.value ? '正在加载…' : '暂无待质检明细'));

const { guiding, closeGuide } = useGuideSwitch(() => canConfirm.value);
const batchLabel = (item: MaterialInbound) =>
  `${item.inbound_number} · ${item.purchase_order_number || '—'} · ${item.lines[0]?.supplier_name_snapshot || '—'}`;
</script>

<template>
  <section v-if="!canConfirm" class="h-full flex-col-center gap-12px">
    <h1 class="text-20px font-600">无权进行品质确认</h1>
    <p class="text-secondary">请联系管理员开通材料品质确认权限。</p>
  </section>
  <section v-else class="h-full min-h-0 flex-col" data-testid="material-quality-confirmation-page">
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <DetailHeader class="shrink-0" title="品质确认" :status="status" :facts="facts">
        <template #actions>
          <ElSelect
            v-if="!recordId"
            v-model="selectedBatchId"
            class="w-320px!"
            aria-label="选择待质检批次"
            filterable
            :disabled="locked"
            :loading="loading"
            placeholder="入库单号 / 采购单号 / 供应商"
            @change="selectBatch()"
          >
            <ElOption v-for="item in batches" :key="item.id" :value="item.id" :label="batchLabel(item)" />
          </ElSelect>
          <ElButton v-if="!guiding" :icon="Guide" :disabled="locked" @click="guiding = true">教我填</ElButton>
          <ElButton :icon="Refresh" :disabled="locked" @click="loadBatches">刷新</ElButton>
        </template>
      </DetailHeader>
      <ElAlert v-if="loadError" class="shrink-0" type="error" :title="loadError" :closable="false" show-icon />

      <PagePanel class="shrink-0" title="品质确认明细" :note="`共 ${rows.length} 项`" flush>
        <template #actions>
          <ElCheckbox
            v-if="materialTables.length > 1"
            v-model="allSelected"
            :indeterminate="selectedRows.length > 0 && !allSelected"
            :disabled="locked"
          >
            全选明细
          </ElCheckbox>
        </template>
        <div
          class="bulk-controls flex flex-wrap items-center gap-8px px-16px py-10px"
          role="group"
          aria-label="批量填写退货"
        >
          <span class="text-secondary">批量填退货</span>
          <ElInput
            v-model="bulk.returnQuantity"
            class="quantity-input w-136px!"
            aria-label="批量退货数量"
            inputmode="decimal"
            maxlength="19"
            :disabled="locked"
          >
            <template #suffix>{{ bulkUnit }}</template>
          </ElInput>
          <ElInput
            v-model="bulk.remark"
            class="w-200px!"
            aria-label="批量质检说明"
            placeholder="批量质检说明（可选）"
            maxlength="3000"
            :disabled="locked"
          />
          <ElButton :disabled="locked || Boolean(loadError)" @click="applyBulk">应用到已勾选</ElButton>
        </div>
        <QualityTable
          :tables="materialTables"
          :loading="loading"
          :locked="locked"
          :empty-text="emptyText"
          @select="setSelected"
        />
        <footer class="flex flex-wrap items-center gap-24px border-t-1 border-line border-solid px-16px py-10px">
          <span>已勾选 {{ selectedRows.length }} 项 · {{ returnCount }} 项有退货</span>
          <strong class="ml-auto font-500" :class="allComplete ? 'text-success' : 'text-warning'">
            {{ progress }}
          </strong>
        </footer>
      </PagePanel>
    </div>

    <FormActions
      class="submit-bar"
      submit-text="确认质检"
      :submitting="confirming"
      :disabled="!canSubmit"
      @submit="confirmInbound"
      @cancel="openReceiptRecords"
    >
      <p class="mr-auto min-w-0 text-secondary">有退货时填写数量和原因。确认质检后生成退货单，并同步调整库存和应付。</p>
      <ElButton :disabled="locked || !batch" @click="saveDraft">保存质检草稿</ElButton>
    </FormActions>
    <QualityGuide v-if="guiding" :form="quality" @close="closeGuide" />
  </section>
</template>
