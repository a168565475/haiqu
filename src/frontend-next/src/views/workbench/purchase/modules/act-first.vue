<script setup lang="ts">
import { computed, ref } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseWorkbenchSummary } from '@/types/purchaseWorkbench';
import ActionLink from '../../components/action-link.vue';
import { dayTag, dayTone } from '../../components/plan-pages';
import RankList from '../../components/rank-list.vue';
import SectionState from '../../components/section-state.vue';
import UrgentRow from '../../components/urgent-row.vue';
import { orderPage, supplierRanks, taskNote } from '../purchase-flow';

/** 今天先做的两件事：催欠得最多的供应商，给最急的任务下单 */
const props = defineProps<{ summary: PurchaseWorkbenchSummary }>();
const emit = defineEmits<{ supplier: [name: string]; tasks: [] }>();

const TOP = 5;
const auth = useAuthStore();
const expanded = ref(false);
const suppliers = computed(() => supplierRanks(props.summary.overdue_suppliers));
const tasks = computed(() => props.summary.unstarted_tasks ?? []);
const canOrder = computed(() => canOpenPage('purchase-order-create', auth));
</script>

<template>
  <div class="act-first">
    <PagePanel title="先催这几家" note="逾期没到齐的材料，欠得多的在前">
      <RankList
        v-if="suppliers.length"
        class="chase"
        tone="danger"
        clickable
        :items="expanded ? suppliers : suppliers.slice(0, TOP)"
        @select="emit('supplier', $event)"
      />
      <SectionState v-else text="没有逾期未到齐的材料。" />
      <ElButton v-if="suppliers.length > TOP" class="mt-8px" link type="primary" @click="expanded = !expanded">
        {{ expanded ? '收起' : `查看其余 ${suppliers.length - TOP} 家` }}
      </ElButton>
    </PagePanel>
    <PagePanel title="先下单这几张" note="最晚下单日早的在前" flush>
      <template v-if="(summary.counts.unstarted ?? 0) > tasks.length" #actions>
        <ElButton link type="primary" @click="emit('tasks')">查看全部 {{ summary.counts.unstarted }} 张</ElButton>
      </template>
      <UrgentRow
        v-for="task in tasks"
        :key="task.row_key"
        :tag="dayTag(task.purchase_days_remaining ?? null)"
        :tone="dayTone(task.purchase_days_remaining ?? null)"
        :title="[task.task_number, task.task_products].filter(Boolean).join(' ')"
        :note="taskNote(task)"
        @open="emit('tasks')"
      >
        <template #action>
          <ActionLink v-if="canOrder" :to="orderPage(task)" label="去下单" :subject="task.task_number" />
        </template>
      </UrgentRow>
      <SectionState v-if="!tasks.length" text="BOM 已确认的任务都下过单了。" />
    </PagePanel>
  </div>
</template>

<style scoped>
.act-first {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

@container (max-width: 760px) {
  .act-first {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
