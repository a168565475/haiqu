<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Refresh } from '@element-plus/icons-vue';
import { fetchMaterialTransfers } from '@/api/inventory';
import { formatQuantity } from '@/utils/format';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { MaterialTransferRecord } from '@/types/inventory';
import { useLocalPaging } from '../use-local-paging';
import { attributeColumns, attributeValue, hasColorIdentity, isTube, transferLines } from './transfer-lines';

const auth = useAuthStore();
const canView = computed(() => canOpenPage('material-inbound-records', auth));
const rows = ref<MaterialTransferRecord[]>([]);
const loading = ref(false);
const error = ref('');

const lineRows = computed(() => transferLines(rows.value));
const attributes = computed(() => attributeColumns(lineRows.value));
const showColorIdentity = computed(() => lineRows.value.some(hasColorIdentity));
const showBarLength = computed(() => lineRows.value.some(isTube));
const { page, pageSize, pageRows } = useLocalPaging(lineRows);

async function refresh() {
  if (!canView.value || loading.value) return;
  loading.value = true;
  error.value = '';
  try {
    rows.value = await fetchMaterialTransfers();
  } catch {
    rows.value = [];
    error.value = '收发记录加载失败，请刷新重试。';
  } finally {
    loading.value = false;
  }
}

onMounted(refresh);
</script>

<template>
  <section v-if="!canView" class="h-full flex-col-center gap-12px">
    <h1 class="text-20px font-600">无权查看收发记录</h1>
    <p class="text-secondary">请联系管理员开通材料收发记录查看权限。</p>
  </section>
  <ListPage v-else title="收发记录" data-testid="material-transfer-records-page">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="refresh">刷新</ElButton>
    </template>
    <ListTable
      v-model:page="page"
      v-model:page-size="pageSize"
      aria-label="材料收发记录"
      :rows="pageRows"
      :total="lineRows.length"
      :loading="loading"
      :error="error"
      error-title="无法显示收发记录"
      @retry="refresh"
    >
      <ElTableColumn label="单号" min-width="132" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">{{ row.record.transfer_number }}</template>
      </ElTableColumn>
      <ElTableColumn label="方向" width="76">
        <template #default="{ row }">
          <StatusTag :tone="row.record.direction === 'IN' ? 'done' : 'waiting'" :label="row.record.direction_display" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="日期" width="108">
        <template #default="{ row }">{{ row.record.transfer_date }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作人" min-width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ row.record.operated_by_name }}</template>
      </ElTableColumn>
      <ElTableColumn label="品名" min-width="130" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.line.material_selection_snapshot?.name || row.line.catalog_name || '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn
        v-for="column in attributes"
        :key="column.key"
        :label="column.label"
        min-width="108"
        show-overflow-tooltip
      >
        <template #default="{ row }">{{ attributeValue(row.line, column.key) }}</template>
      </ElTableColumn>
      <template v-if="showColorIdentity">
        <ElTableColumn label="色卡" min-width="96" show-overflow-tooltip>
          <template #default="{ row }">{{ row.line.material_selection_snapshot?.color_card || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="色号" min-width="88" show-overflow-tooltip>
          <template #default="{ row }">{{ row.line.material_selection_snapshot?.color_code || '—' }}</template>
        </ElTableColumn>
      </template>
      <ElTableColumn label="数量" min-width="88" align="right">
        <template #default="{ row }">{{ formatQuantity(row.line.quantity) }}</template>
      </ElTableColumn>
      <ElTableColumn label="单位" width="64">
        <template #default="{ row }">
          {{ row.line.material_selection_snapshot?.unit_name || row.line.unit_name || '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="showBarLength" label="单根原长（m）" width="120" align="right">
        <template #default="{ row }">{{ isTube(row) ? formatQuantity(row.line.raw_bar_length_m) : '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="仓库" min-width="108" show-overflow-tooltip>
        <template #default="{ row }">{{ row.line.warehouse_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="库区" min-width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ row.line.zone_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="备注" min-width="140" show-overflow-tooltip>
        <template #default="{ row }">{{ row.record.remark || '—' }}</template>
      </ElTableColumn>
      <template #empty>暂无材料收发记录</template>
    </ListTable>
  </ListPage>
</template>
