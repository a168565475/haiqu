<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import ListTable from '@/components/list/list-table.vue';
import type { WorkbenchDayCell, WorkbenchEmployeeRow } from '@/types/attendance';

interface DetailRow {
  id: string;
  emp: WorkbenchEmployeeRow;
  date: string;
  cell: WorkbenchDayCell;
}

/** 一天一行的明细 */
const props = defineProps<{ rows: DetailRow[]; loading: boolean; emptyText: string; canWrite: boolean }>();
const emit = defineEmits<{ openDay: [emp: WorkbenchEmployeeRow, ymd: string] }>();

const page = ref(1);
const pageSize = ref(50);
const lastPage = computed(() => Math.max(1, Math.ceil(props.rows.length / pageSize.value)));
const visible = computed(() => props.rows.slice((page.value - 1) * pageSize.value, page.value * pageSize.value));
watch(lastPage, last => {
  page.value = Math.min(page.value, last);
});

const cellOf = (row: DetailRow): Partial<WorkbenchDayCell> => row.cell ?? {};

function noteOf(row: DetailRow) {
  const { override, daily_summary: daily } = cellOf(row);
  const text = override?.fine_reason || override?.remark;
  return text ? { text, warn: false } : { text: daily?.exceptions?.join('、') ?? '', warn: true };
}
</script>

<template>
  <ListTable
    v-model:page="page"
    v-model:page-size="pageSize"
    :rows="visible"
    :total="rows.length"
    :loading="loading"
    error=""
    error-title=""
  >
    <ElTableColumn label="姓名" width="110">
      <template #default="{ row }">
        <strong class="font-600">{{ row.emp?.name }}</strong>
      </template>
    </ElTableColumn>
    <ElTableColumn prop="date" label="日期" width="120" />
    <ElTableColumn label="上班打卡" width="100">
      <template #default="{ row }">
        <span :class="{ 'text-danger': cellOf(row).in_warn }">{{ cellOf(row).in_time || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="下班打卡" width="100">
      <template #default="{ row }">
        <span :class="{ 'text-danger': cellOf(row).out_warn }">{{ cellOf(row).out_time || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="工时" width="80" align="right">
      <template #default="{ row }">{{ (cellOf(row).hours ?? 0) > 0 ? `${cellOf(row).hours}h` : '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="110">
      <template #default="{ row }">
        <span :class="{ 'text-danger': cellOf(row).is_abnormal }">{{ cellOf(row).label || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="当日扣款" width="100" align="right">
      <template #default="{ row }">
        <span v-if="(cellOf(row).fine_amount ?? 0) > 0" class="text-danger">-¥{{ cellOf(row).fine_amount }}</span>
        <template v-else>—</template>
      </template>
    </ElTableColumn>
    <ElTableColumn label="备注" min-width="200" show-overflow-tooltip>
      <template #default="{ row }">
        <span v-if="(cellOf(row).attachment_count ?? 0) > 0" class="mr-8px text-secondary">
          图{{ cellOf(row).attachment_count }}
        </span>
        <span :class="{ 'text-danger': noteOf(row).warn }">{{ noteOf(row).text }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="110" fixed="right">
      <template #default="{ row }">
        <ElButton size="small" type="primary" plain @click="emit('openDay', row.emp, row.date)">
          {{ canWrite ? '核对 / 补录' : '查看' }}
        </ElButton>
      </template>
    </ElTableColumn>
    <template #empty>{{ emptyText }}</template>
  </ListTable>
</template>
