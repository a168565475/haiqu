<script setup lang="ts">
import { computed, ref } from 'vue';
import { fetchReceiptAttachment } from '@/api/financeReceipts';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { Receipt, ReceiptFile } from '@/types/financeReceipts';
import AmountList from '../amount-list.vue';
import FactGrid from '../fact-grid.vue';
import ImagePreview from '../image-preview.vue';
import { loadMessage } from '../request-error';
import { useImagePreview } from '../use-image-preview';
import { documentTag, receiptTypeText } from './receipt-labels';

/** 收款单内容：到账、使用的订金、水单和本单金额 */
const props = defineProps<{ record: Receipt }>();
const loadingFile = ref('');
const error = ref('');
const { preview, showPreview, hidePreview } = useImagePreview(cause => {
  error.value = loadMessage(cause, '水单读取失败，请重试。');
});

const scanNote = (file: ReceiptFile) =>
  ['PENDING', 'INFECTED', 'FAILED'].includes(file.scan_status) ? ` · ${file.scan_label}` : '';
const files = computed(() => [
  ...props.record.attachments.map(file => ({
    key: file.file_id,
    file,
    name: `${file.original_name}${scanNote(file)}`,
    action: '查看水单'
  })),
  ...props.record.inherited_attachments.map(file => ({
    key: `${file.deposit_receipt_id}-${file.file_id}`,
    file,
    name: `${file.deposit_number} 原水单${scanNote(file)}`,
    action: '查看原水单'
  }))
]);

async function show(key: string, file: ReceiptFile) {
  loadingFile.value = key;
  error.value = '';
  await showPreview(file.original_name, () => fetchReceiptAttachment(props.record.id, file.file_id));
  loadingFile.value = '';
}

const facts = computed(() => [
  { label: '生产任务单', value: props.record.statement_snapshot.task_number },
  { label: '所属对账单', value: props.record.statement_snapshot.number },
  { label: '往来业务员', value: props.record.statement_snapshot.salesperson_name },
  { label: '收款人', value: props.record.operator.name },
  { label: '登记时间', value: formatDateTime(props.record.created_at) }
]);
const amountRows = computed(() => {
  const { record } = props;
  const middle =
    record.receipt_type === 'DEPOSIT'
      ? [{ label: '订金金额', value: record.deposit_amount }]
      : [
          { label: '订金抵扣', value: record.allocated_deposit_amount },
          { label: '折让', value: record.discount_amount }
        ];
  return [
    { label: '实际到账', value: record.cash_amount },
    ...middle,
    { label: '本单核销', value: record.settled_amount, strong: true },
    { label: '手续费（不抵债）', value: record.fee_amount, divider: true },
    { label: '本单登记前未付', value: record.outstanding_before },
    { label: '本单登记后未付', value: record.outstanding_after }
  ];
});
</script>

<template>
  <div class="flex-col gap-16px">
    <header class="flex-y-center gap-12px">
      <h2 class="text-16px font-600">{{ record.number }}</h2>
      <span class="text-secondary">{{ receiptTypeText(record.receipt_type) }}</span>
      <StatusTag v-bind="documentTag(record.status)" />
    </header>
    <ElAlert
      v-if="record.status === 'VOID'"
      :title="`作废原因：${record.void_reason}`"
      type="warning"
      :closable="false"
    />
    <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    <FactGrid :facts="facts" />
    <div class="receipt-workspace">
      <div class="min-w-0 flex-col gap-20px">
        <section class="flex-col gap-8px">
          <h3 class="text-14px font-600">到账明细</h3>
          <ElTable v-if="record.account_lines.length" :data="record.account_lines" row-key="id">
            <ElTableColumn label="收款账户" min-width="240">
              <template #default="{ row }">
                <div class="py-6px leading-20px">
                  <strong class="font-500">{{ row.account_snapshot.name }}</strong>
                  <span class="block select-text break-all tabular-nums">
                    {{ row.account_snapshot.account_number }}
                  </span>
                  <span class="block text-12px text-secondary">
                    {{ row.account_snapshot.account_type }} · {{ row.account_snapshot.category }} ·
                    {{ row.account_snapshot.code }} · {{ row.account_snapshot.currency_code }}
                  </span>
                </div>
              </template>
            </ElTableColumn>
            <ElTableColumn prop="cash_amount" label="实际到账（元）" width="130" align="right" />
            <ElTableColumn prop="fee_amount" label="手续费（元）" width="110" align="right" />
            <ElTableColumn prop="received_on" label="到账日期" width="110" />
          </ElTable>
          <p v-else class="text-secondary">本单仅订金核销，没有新银行到账。</p>
        </section>
        <section v-if="record.allocations.length" class="flex-col gap-8px">
          <h3 class="text-14px font-600">使用的订金</h3>
          <ElTable :data="record.allocations" row-key="id">
            <ElTableColumn prop="deposit_number" label="订金收款单" min-width="170" />
            <ElTableColumn prop="amount" label="本次核销（元）" width="140" align="right" />
            <ElTableColumn label="使用情况" width="120">
              <template #default="{ row }">{{ row.is_active ? '本单已使用' : '已释放' }}</template>
            </ElTableColumn>
          </ElTable>
        </section>
        <section class="flex-col gap-8px">
          <h3 class="text-14px font-600">水单</h3>
          <p v-if="!files.length" class="text-secondary">没有水单关联记录。</p>
          <div
            v-for="item in files"
            :key="item.key"
            class="flex-y-center gap-12px border-1 border-line rounded-6px border-solid px-12px py-8px"
          >
            <span class="min-w-0 break-all">{{ item.name }}</span>
            <ElButton
              class="ml-auto"
              link
              type="primary"
              :loading="loadingFile === item.key"
              :disabled="Boolean(loadingFile)"
              @click="show(item.key, item.file)"
            >
              {{ item.action }}
            </ElButton>
          </div>
        </section>
        <p class="text-secondary">生效金额不能直接修改。需要更正时，先核对作废影响，再重新登记。</p>
      </div>
      <aside class="summary-panel" aria-label="本单金额">
        <h3 class="text-14px font-600">本单金额</h3>
        <p class="mb-8px text-12px text-secondary">
          {{ record.status === 'VOID' ? '历史记录，不计入当前余额' : '有效收款记录' }}
        </p>
        <AmountList :rows="amountRows" />
        <p class="mt-10px text-12px text-secondary">
          {{
            record.receipt_type === 'DEPOSIT'
              ? '订金登记未减少未付，后续在本账单按需抵扣。'
              : '核销 = 实际到账 + 所用订金；折让不计入现金。'
          }}
        </p>
      </aside>
    </div>
    <ImagePreview :image="preview" @close="hidePreview" />
  </div>
</template>

<style scoped lang="scss">
@use './workspace' as *;

.receipt-workspace {
  @include receipt-workspace;
}

.summary-panel {
  @include summary-panel;
}
</style>
