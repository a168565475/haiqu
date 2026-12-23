<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { isCancel } from 'axios';
import { listPayableReconciliation, resolvePayableReconciliation } from '@/api/financeManualPayables';
import { useAuthStore } from '@/stores/auth';
import type { PayableReconciliationRow } from '@/types/financeManualPayables';
import { loadMessage } from '../request-error';

/** 财务手录与仓库收货逐行核对：同一批只算一次货款，不同业务分别计算 */
const props = defineProps<{ id: string; source: 'manual' | 'warehouse' }>();
const emit = defineEmits<{ changed: [] }>();

const auth = useAuthStore();
const canResolve = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('finance.confirm_purchasepayable')
);
const rows = ref<PayableReconciliationRow[]>([]);
const selected = ref<PayableReconciliationRow>();
const choice = ref<'COVER' | 'INDEPENDENT'>('COVER');
const quantity = ref('');
const amount = ref('');
const loading = ref(false);
const saving = ref(false);
const error = ref('');
let controller: AbortController | undefined;

const isOpen = (row: PayableReconciliationRow) =>
  row.manual_status !== 'CONFIRMED' || row.warehouse_status !== 'WAITING_PAYMENT';
const text = (...parts: Array<string | null>) => parts.filter(Boolean).join(' ');

async function load() {
  controller?.abort();
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = '';
  rows.value = [];
  selected.value = undefined;
  try {
    const result = await listPayableReconciliation(props.id, props.source, request.signal);
    if (controller === request) rows.value = result;
  } catch (cause) {
    if (controller === request && !isCancel(cause)) error.value = loadMessage(cause, '收货核对加载失败');
  } finally {
    if (controller === request) loading.value = false;
  }
}

function select(row: PayableReconciliationRow) {
  selected.value = row;
  choice.value = row.decision || 'COVER';
  quantity.value = row.quantity ?? '';
  amount.value = row.amount ?? '';
  error.value = '';
}

async function save() {
  const row = selected.value;
  if (!row || saving.value) return;
  if (choice.value === 'COVER' && (!quantity.value.trim() || !amount.value.trim())) {
    error.value = '请填写这两行重合的数量和货款。';
    return;
  }
  error.value = '';
  saving.value = true;
  try {
    await resolvePayableReconciliation(row, choice.value, quantity.value, amount.value, row.manual_etag);
    ElMessage.success('已保存核对结果');
    emit('changed');
    await load();
  } catch (cause) {
    error.value = loadMessage(cause, '核对保存失败，请刷新后核对最新明细。');
  } finally {
    saving.value = false;
  }
}

watch(() => [props.id, props.source], load, { immediate: true });
onBeforeUnmount(() => {
  controller?.abort();
  controller = undefined;
});
</script>

<template>
  <section v-loading="loading" class="flex-col gap-12px">
    <ElAlert v-if="error" type="error" :closable="false" :title="error">
      <ElButton link type="primary" :disabled="saving" @click="load">重新读取</ElButton>
    </ElAlert>
    <ElTable :data="rows" empty-text="未发现需要核对的收货行">
      <ElTableColumn label="财务手录" min-width="230">
        <template #default="{ row }">
          <div class="py-5px leading-20px">
            <strong class="block font-500">
              {{ text(row.manual_task_number, row.manual_item, row.manual_specification) }}
            </strong>
            <span class="block tabular-nums">
              {{ row.manual_quantity }} {{ row.manual_unit }} · {{ row.manual_amount ?? '待核价' }}
            </span>
            <span class="block text-12px text-secondary">
              {{ row.manual_number }} · {{ row.manual_date }} · 原单号 {{ row.manual_document_number || '—' }}
            </span>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="仓库收货" min-width="230">
        <template #default="{ row }">
          <div class="py-5px leading-20px">
            <strong class="block font-500">
              {{ text(row.warehouse_task_number, row.warehouse_item, row.warehouse_specification) }}
            </strong>
            <span class="block tabular-nums">
              {{ row.warehouse_quantity ?? '—' }} {{ row.warehouse_unit }} · {{ row.warehouse_amount ?? '待核价' }}
            </span>
            <span class="block text-12px text-secondary">
              {{ row.warehouse_inbound_number }} · {{ row.warehouse_date }}
            </span>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="核对结果" min-width="180">
        <template #default="{ row }">
          <span v-if="row.decision === 'COVER'">
            同批 · {{ row.quantity }} {{ row.manual_unit }} / {{ row.amount }} 元
          </span>
          <span v-else-if="row.decision === 'INDEPENDENT'">不同业务</span>
          <span v-if="row.needs_review" class="block text-warning">
            {{ row.decision ? '来源有变化，需重核' : '待财务核对' }}
          </span>
          <span v-if="row.reason" class="block text-12px text-secondary">{{ row.reason }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="canResolve" label="操作" width="110" fixed="right">
        <template #default="{ row }">
          <ElButton v-if="isOpen(row)" size="small" type="primary" plain :disabled="saving" @click="select(row)">
            {{ row.decision ? '重新核对' : '核对这两行' }}
          </ElButton>
        </template>
      </ElTableColumn>
    </ElTable>
    <form
      v-if="selected"
      class="flex flex-wrap items-center gap-12px border-1 border-line rounded-8px border-solid p-12px"
      @submit.prevent="save"
    >
      <strong class="font-600">{{ selected.manual_item }} / {{ selected.warehouse_item }}</strong>
      <ElRadioGroup v-model="choice" :disabled="saving" aria-label="核对关系">
        <ElRadioButton value="COVER">同一批收货</ElRadioButton>
        <ElRadioButton value="INDEPENDENT">不同业务</ElRadioButton>
      </ElRadioGroup>
      <template v-if="choice === 'COVER'">
        <label class="flex-y-center gap-8px">
          重合数量（{{ selected.manual_unit }}）
          <ElInput v-model="quantity" class="!w-112px" :disabled="saving" inputmode="decimal" />
        </label>
        <label class="flex-y-center gap-8px">
          重合货款（元）
          <ElInput v-model="amount" class="!w-112px" :disabled="saving" inputmode="decimal" />
        </label>
      </template>
      <ElButton native-type="submit" type="primary" :loading="saving">保存核对</ElButton>
      <ElButton :disabled="saving" @click="selected = undefined">取消</ElButton>
    </form>
  </section>
</template>
