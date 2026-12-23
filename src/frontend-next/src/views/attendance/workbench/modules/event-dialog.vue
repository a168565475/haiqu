<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { WorkbenchDayAttachment, WorkbenchEmployeeRow } from '@/types/attendance';
import { formatMoney } from '../../components/amount';
import type { EventRow } from '../month-view';

/** 本月每天登记的扣款、预支和事件 */
defineProps<{ month: string; rows: EventRow[]; canWrite: boolean }>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ openDay: [emp: WorkbenchEmployeeRow, ymd: string] }>();

const attachmentsOf = (row: { attachments?: WorkbenchDayAttachment[] }) => row.attachments ?? [];

function editRow(row: EventRow) {
  open.value = false;
  emit('openDay', row.emp, row.date);
}
</script>

<template>
  <AppWindowDialog v-model="open" :title="`${month} 每日事件、扣款与预支记录（共 ${rows.length} 条）`" :width="960">
    <ElTable :data="rows" row-key="id" max-height="520">
      <ElTableColumn prop="date" label="日期" width="110" />
      <ElTableColumn label="姓名" width="96">
        <template #default="{ row }">
          <strong class="font-600">{{ row.emp?.name }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn label="当日扣款" width="110" align="right">
        <template #default="{ row }">
          <span v-if="row.fineAmount > 0" class="text-danger">-¥{{ formatMoney(row.fineAmount) }}</span>
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="当日预支" width="110" align="right">
        <template #default="{ row }">{{ row.advanceAmount > 0 ? `¥${formatMoney(row.advanceAmount)}` : '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="事件 / 预支说明" min-width="220">
        <template #default="{ row }">{{ row.reason || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="凭证图片" width="180">
        <template #default="{ row }">
          <div v-if="attachmentsOf(row).length" class="flex flex-wrap gap-4px">
            <ElImage
              v-for="(item, index) in attachmentsOf(row)"
              :key="item.id"
              class="h-32px w-32px rounded-4px"
              :src="item.preview_url"
              :preview-src-list="attachmentsOf(row).map(attachment => attachment.preview_url)"
              :initial-index="index"
              preview-teleported
              fit="cover"
            />
          </div>
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right">
        <template #default="{ row }">
          <ElButton size="small" type="primary" plain @click="editRow(row)">{{ canWrite ? '编辑' : '查看' }}</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>本月暂无每日事件或扣款记录。点击考勤月表中任意一天即可登记。</template>
    </ElTable>
    <template #footer><ElButton @click="open = false">关闭</ElButton></template>
  </AppWindowDialog>
</template>
