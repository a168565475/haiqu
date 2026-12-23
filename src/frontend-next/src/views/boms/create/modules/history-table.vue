<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import type { Bom } from '@/types/bom';

defineProps<{ rows: Bom[]; loading: boolean; selectedId?: string }>();
const emit = defineEmits<{ select: [bom: Bom] }>();

const asBom = (row: unknown) => row as Bom;
</script>

<template>
  <ElTable
    v-loading="loading"
    :data="rows"
    row-key="id"
    height="100%"
    class="history-table"
    @row-click="emit('select', asBom($event))"
  >
    <ElTableColumn width="44" align="center">
      <template #default="{ row }">
        <ElRadio
          :model-value="selectedId"
          :value="row.id"
          :aria-label="`复制 ${row.bom_number}`"
          @click.stop
          @change="emit('select', asBom(row))"
        >
          <span></span>
        </ElRadio>
      </template>
    </ElTableColumn>
    <ElTableColumn label="生产任务单 / BOM 编号" min-width="210">
      <template #default="{ row }"><TitleCell :title="row.production_task_number" :note="row.bom_number" /></template>
    </ElTableColumn>
    <ElTableColumn prop="product_name_snapshot" label="产品名称" min-width="140" show-overflow-tooltip />
    <ElTableColumn label="颜色" min-width="120" show-overflow-tooltip>
      <template #default="{ row }">{{ row.product_color_snapshot || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="数量" width="110" align="right">
      <template #default="{ row }">{{ formatQuantity(row.order_quantity, row.product_unit_name) }}</template>
    </ElTableColumn>
    <ElTableColumn label="用料" width="104">
      <template #default="{ row }">{{ row.section_count }} 类 {{ row.line_count }} 行</template>
    </ElTableColumn>
    <ElTableColumn label="版本" width="64">
      <template #default="{ row }">V{{ row.version_number }}</template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="96">
      <template #default="{ row }">
        <StatusTag :label="row.status_display" :tone="row.status === 'VERIFIED' ? 'active' : 'waiting'" />
      </template>
    </ElTableColumn>
    <template #empty>{{ loading ? ' ' : '没有找到可复制的历史 BOM' }}</template>
  </ElTable>
</template>

<style scoped lang="scss">
.history-table {
  :deep(.el-table__row) {
    cursor: pointer;
  }

  .el-radio {
    height: auto;
    margin: 0;
  }

  :deep(.el-radio__label) {
    padding: 0;
  }
}
</style>
