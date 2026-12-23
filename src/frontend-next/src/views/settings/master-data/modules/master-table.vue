<script setup lang="ts">
import { computed } from 'vue';
import { useWindowSize } from '@vueuse/core';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { MasterDataRecord } from '@/types/referenceData';
import { cellValue, columnsOf, countryFlagUrl } from '../master-columns';

const props = defineProps<{ rows: MasterDataRecord[]; categoryKey: string; canChange: boolean }>();
const emit = defineEmits<{
  edit: [row: MasterDataRecord];
  status: [row: MasterDataRecord];
  archive: [row: MasterDataRecord];
}>();

const { width } = useWindowSize();
const columns = computed(() => columnsOf(props.categoryKey, width.value >= 1600));
const isFlagColumn = (key: string) => props.categoryKey === 'country' && key === 'chinese_name';

/** 汇率只能追加更正，没有停用和归档 */
function actionsOf(row: MasterDataRecord) {
  if (props.categoryKey === 'exchangeRate') return [{ key: 'edit' as const, label: '更正' }];
  return [
    { key: 'edit' as const, label: '编辑' },
    { key: 'status' as const, label: row.status === 'ACTIVE' ? '停用' : '启用' },
    { key: 'archive' as const, label: '归档', danger: true, divided: true }
  ];
}

function handleAction(key: 'edit' | 'status' | 'archive', row: MasterDataRecord) {
  if (key === 'edit') emit('edit', row);
  else if (key === 'status') emit('status', row);
  else emit('archive', row);
}
</script>

<template>
  <ElTable :data="rows" data-testid="master-data-table" height="100%" row-key="id">
    <ElTableColumn
      v-for="column in columns"
      :key="column.key"
      :label="column.label"
      :min-width="column.minWidth"
      show-overflow-tooltip
    >
      <template #default="{ row }">
        <StatusTag
          v-if="column.key === 'status'"
          :tone="row.status === 'ACTIVE' ? 'done' : 'neutral'"
          :label="row.status === 'ACTIVE' ? '启用' : '停用'"
        />
        <span v-else-if="isFlagColumn(column.key)" class="inline-flex items-center gap-8px">
          <img
            v-if="countryFlagUrl(row.code)"
            class="h-14px w-20px"
            data-testid="country-flag"
            :src="countryFlagUrl(row.code)"
            :alt="`${row.chinese_name}国旗`"
            loading="lazy"
          />
          {{ row.chinese_name }}
        </span>
        <template v-else>{{ cellValue(row, column.key) }}</template>
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="canChange" label="操作" width="130" fixed="right">
      <template #default="{ row }">
        <RowActions
          :label="`${row.chinese_name || '记录'}操作`"
          :actions="actionsOf(row)"
          @select="handleAction($event, row)"
        />
      </template>
    </ElTableColumn>
  </ElTable>
</template>
