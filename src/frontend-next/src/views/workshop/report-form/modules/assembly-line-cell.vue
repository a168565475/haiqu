<script setup lang="ts">
import { computed } from 'vue';
import { assemblyLines, productionLineSummary } from '../report-rows';
import type { ReportRow } from '../report-rows';
import EmployeeColumns from './employee-columns.vue';

/** 装配线：一人直接选，多人点开逐人选 */
const props = defineProps<{ row: ReportRow }>();
const first = computed(() => props.row.entries[0]);
const panelId = computed(() => `wr-report-assembly-lines-${props.row.key}`);

function focusFirst() {
  document.getElementById(panelId.value)?.querySelector('select')?.focus();
}
</script>

<template>
  <ElPopover
    v-if="row.entries.length > 1"
    trigger="click"
    placement="bottom-start"
    width="max-content"
    :persistent="false"
    popper-class="wr-report-assembly-line-popover"
    @after-enter="focusFirst"
  >
    <template #reference>
      <ElButton
        class="line-summary"
        link
        type="primary"
        aria-label="调整员工装配线"
        :title="productionLineSummary(row)"
      >
        {{ productionLineSummary(row) }}
      </ElButton>
    </template>
    <EmployeeColumns :id="panelId" v-slot="{ entry, employeeName }" :row="row">
      <!-- 浮层点外面就收起，下拉菜单若另开浮层会把它关掉，所以用原生下拉 -->
      <select v-model="entry.production_line" class="erp-list-control w-full" :aria-label="`${employeeName}装配线`">
        <option :value="null" disabled>装配线</option>
        <option v-for="line in assemblyLines" :key="line" :value="line">{{ line }}线</option>
      </select>
    </EmployeeColumns>
  </ElPopover>
  <ElSelect v-else v-model="first.production_line" class="max-w-112px" aria-label="装配线" placeholder="选择">
    <ElOption v-for="line in assemblyLines" :key="line" :label="`${line}线`" :value="line" />
  </ElSelect>
</template>

<style scoped lang="scss">
.line-summary {
  max-width: 100%;

  :deep(> span) {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
</style>
