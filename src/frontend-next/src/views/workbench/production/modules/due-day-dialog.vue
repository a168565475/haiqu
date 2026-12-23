<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { ProductionDashboardTask } from '@/types/productionDashboard';
import { taskName } from '@/views/workbench/production/taskProgress';
import SectionState from '../../components/section-state.vue';
import { quantity } from '../presentation';
import { DUE_PAGE_SIZE } from '../use-due-day';
import type { DueDay } from '../use-due-day';
import SafeLink from './safe-link.vue';

const props = defineProps<{ dueDay: DueDay }>();
const { selectedDate, dateDialog, dateData, dateLoading, dateError, datePage, dateState, loadDate } = props.dueDay;

// 点了链接会离开本页，窗口一起关掉；没有链接的行点了不关
function closeOnLink(event: MouseEvent) {
  if (event.target instanceof Element && event.target.closest('a')) dateDialog.value = false;
}
const rowKey = (row: ProductionDashboardTask) => row.id;
</script>

<template>
  <AppWindowDialog v-model="dateDialog" :title="`${selectedDate} 到期任务`" :width="680" :height="480" destroy-on-close>
    <div data-testid="production-due-dialog" :data-state="dateState" :aria-busy="dateLoading">
      <SectionState v-if="dateState === 'loading'" loading text="正在读取该日任务…" />
      <SectionState v-else-if="dateState === 'forbidden'" text="没有此日期任务明细的查看权限" />
      <SectionState v-else-if="dateState === 'error'" :error="dateError" @retry="loadDate(datePage)" />
      <template v-else>
        <p class="mb-8px text-secondary">
          共 {{ quantity(dateData?.total ?? 0) }} 单，本页 {{ dateData?.items.length ?? 0 }} 单。
        </p>
        <ElTable v-if="dateData?.items.length" :data="dateData.items" :row-key="rowKey" @click="closeOnLink">
          <ElTableColumn label="生产任务单号" min-width="140">
            <template #default="{ row }"><SafeLink :href="row.href" :text="row.task_number" /></template>
          </ElTableColumn>
          <ElTableColumn label="产品" min-width="200">
            <template #default="{ row }">{{ taskName(row) }}</template>
          </ElTableColumn>
          <ElTableColumn prop="status_display" label="任务状态" width="110" />
        </ElTable>
        <SectionState v-else text="当前筛选条件下，该日没有到期任务。" />
      </template>
    </div>
    <template #footer>
      <span v-if="dateData" class="mr-12px text-secondary">第 {{ datePage }} 页</span>
      <ElButton :disabled="dateLoading || datePage <= 1 || dateState === 'forbidden'" @click="loadDate(datePage - 1)">
        上一页
      </ElButton>
      <ElButton
        data-testid="production-due-next"
        :disabled="dateLoading || !dateData || datePage * DUE_PAGE_SIZE >= dateData.total"
        @click="loadDate(datePage + 1)"
      >
        下一页
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
