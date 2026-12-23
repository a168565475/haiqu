<script setup lang="ts">
import { ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { listManualPayables } from '@/api/financeManualPayables';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { ManualPayable } from '@/types/financeManualPayables';
import PanelTable from '../panel-table.vue';
import { usePanelList } from '../use-panel-list';
import ManualDetail from './manual-detail.vue';
import ManualEntry from './manual-entry.vue';
import { manualStatusTag } from './manual-labels';
import type { PartyArchive } from './use-manual-entry';

/** 财务手录应付：列表、录入和详情。列表没显示时也能从别的来源直接手录 */
const props = defineProps<{ showList: boolean; partyType: 'SUPPLIER' | 'FACTORY'; query: string }>();
const emit = defineEmits<{ clearSearch: [] }>();

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const allowed = (action: 'add' | 'change' | 'confirm') =>
  auth.user?.is_superuser === true || auth.hasPermission(`finance.${action}_purchasepayable`);

const { rows, total, page, pageSize, loading, error, reload, changePage } = usePanelList<ManualPayable>({
  watch: () => props.query,
  fetch: (nextPage, signal) => listManualPayables(nextPage, props.query, signal, { party_type: props.partyType }),
  errorText: '手录应付加载失败',
  enabled: () => props.showList
});

const creating = ref(false);
const detailId = ref('');
const defaultType: PartyArchive = props.partyType === 'FACTORY' ? 'factories' : 'suppliers';

function begin() {
  if (!allowed('add')) return;
  detailId.value = '';
  creating.value = true;
}

function open(id: string) {
  detailId.value = id;
}

function saved(record: ManualPayable) {
  creating.value = false;
  reload();
  open(record.id);
}

function closeDetail() {
  detailId.value = '';
  if (route.query.manual_id) router.replace({ query: { ...route.query, manual_id: undefined } });
}

watch(
  () => route.query.manual_id,
  id => {
    detailId.value = typeof id === 'string' ? id : '';
  },
  { immediate: true }
);
defineExpose({ begin });
</script>

<template>
  <PanelTable
    v-if="showList"
    :rows="rows"
    :total="total"
    :page="page"
    :page-size="pageSize"
    :loading="loading"
    :error="error"
    error-title="手录应付加载失败"
    @retry="reload"
    @update:page="changePage"
    @row-dblclick="(row: ManualPayable) => open(row.id)"
  >
    <ElTableColumn label="财务手录单号" min-width="165" fixed="left">
      <template #default="{ row }">
        <ElButton link type="primary" @click="open(row.id)">{{ row.number }}</ElButton>
      </template>
    </ElTableColumn>
    <ElTableColumn prop="party_name" label="往来单位" min-width="180" show-overflow-tooltip />
    <ElTableColumn prop="business_date" label="收货日期" width="112" />
    <ElTableColumn prop="document_number" label="原单号" min-width="130" show-overflow-tooltip />
    <ElTableColumn label="应付金额（元）" align="right" width="132">
      <template #default="{ row }">{{ row.amount ?? '待核价' }}</template>
    </ElTableColumn>
    <ElTableColumn label="已付金额" align="right" width="112">
      <template #default="{ row }">{{ row.paid_amount ?? '0.00' }}</template>
    </ElTableColumn>
    <ElTableColumn label="剩余未付" align="right" width="112">
      <template #default="{ row }">{{ row.remaining_amount ?? row.amount ?? '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="96">
      <template #default="{ row }"><StatusTag v-bind="manualStatusTag(row)" /></template>
    </ElTableColumn>
    <template #empty>
      <strong class="text-ink font-600">{{ query ? '没有匹配的手录应付' : '暂无财务手录应付' }}</strong>
      <ElButton v-if="query" @click="emit('clearSearch')">清除筛选</ElButton>
      <ElButton v-else-if="allowed('add')" type="primary" @click="begin">新增手录</ElButton>
    </template>
  </PanelTable>
  <ManualEntry
    v-if="creating"
    :default-party-type="defaultType"
    :can-confirm="allowed('confirm')"
    @close="creating = false"
    @saved="saved"
  />
  <ManualDetail
    :id="detailId"
    :can-change="allowed('change')"
    :can-confirm="allowed('confirm')"
    @close="closeDetail"
    @changed="reload"
  />
</template>
