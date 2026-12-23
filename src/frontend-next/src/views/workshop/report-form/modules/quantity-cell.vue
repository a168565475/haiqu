<script setup lang="ts">
import { computed } from 'vue';
import { focusTableInputBelow, inputBelow } from '@/utils/tableInputFocus';
import { quantitySummary } from '../report-rows';
import type { ReportRow } from '../report-rows';
import { injectReportForm } from '../use-report-form';
import EmployeeColumns from './employee-columns.vue';

/** 本次报工数量：一人直接填，多人点开逐人填；超过剩余可报时变红并写明上限 */
const props = defineProps<{ row: ReportRow }>();
const { overReportMessage } = injectReportForm();

const first = computed(() => props.row.entries[0]);
const message = computed(() => overReportMessage(props.row));
const isGroup = computed(() => props.row.line?.counting_mode === 'GROUP');
const summaryId = computed(() => `wr-quantity-summary-${props.row.key}`);
const panelId = computed(() => `wr-report-quantities-${props.row.key}`);

function focusFirst() {
  document.getElementById(panelId.value)?.querySelector('input')?.focus();
}

/** 浮层里按回车依次到下一名员工，填完最后一人跳到表格下一行 */
function moveDown(event: KeyboardEvent, hide: () => void) {
  focusTableInputBelow(event, 'input', () => {
    const next = inputBelow(document.getElementById(summaryId.value));
    if (next) hide();
    return next;
  });
}
</script>

<template>
  <div class="quantity-cell" :class="{ 'is-error': message }" data-testid="quantity-cell">
    <ElPopover
      v-if="row.entries.length > 1"
      trigger="click"
      placement="bottom-end"
      width="max-content"
      :persistent="false"
      popper-class="wr-report-quantity-popover"
      @after-enter="focusFirst"
    >
      <template #reference>
        <ElInput
          :id="summaryId"
          class="quantity-summary max-w-112px"
          :model-value="quantitySummary(row)"
          readonly
          data-table-focus
          data-testid="quantity-summary"
          placeholder="填写数量"
          aria-label="填写员工报工数量"
          :title="quantitySummary(row)"
          :aria-invalid="Boolean(message)"
        >
          <template v-if="isGroup" #append>套</template>
        </ElInput>
      </template>
      <template #default="{ hide }">
        <!-- hq-guide-leave-quantities 由操作引导发出，离开这一步时收起浮层 -->
        <EmployeeColumns
          :id="panelId"
          v-slot="{ entry, employeeName }"
          :row="row"
          @keydown.down.enter="moveDown($event, hide)"
          @hq-guide-leave-quantities="hide()"
        >
          <ElInput
            v-model="entry.quantity"
            inputmode="numeric"
            placeholder="数量"
            :aria-label="`${employeeName}报工数量`"
          />
        </EmployeeColumns>
      </template>
    </ElPopover>
    <ElInput
      v-else
      v-model="first.quantity"
      class="max-w-112px"
      aria-label="本次报工数量"
      inputmode="numeric"
      :aria-invalid="Boolean(message)"
    >
      <template v-if="isGroup" #append>套</template>
    </ElInput>
    <p v-if="message" class="mt-2px text-12px text-danger leading-16px">{{ message }}</p>
  </div>
</template>

<style scoped lang="scss">
.quantity-cell {
  padding: 4px 0;

  :deep(.el-input-group__append) {
    padding: 0 8px;
  }

  &.is-error :deep(.el-input__wrapper) {
    box-shadow: 0 0 0 1px var(--erp-color-danger) inset;
  }
}

.quantity-summary :deep(.el-input__inner) {
  cursor: pointer;
}
</style>
