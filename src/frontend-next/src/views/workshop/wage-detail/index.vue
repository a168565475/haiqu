<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { formatDateTime } from '@/utils/format';
import { formatWageMoney } from '@/utils/wageMoney';
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { craftNames, schemeType, wageStatusText, wageStatusTone } from '../wage-list/scheme-display';
import LineTable from './modules/line-table.vue';
import { useWageDetail } from './use-wage-detail';

const router = useRouter();
const {
  scheme,
  loading,
  loadError,
  acting,
  showWithdraw,
  showEdit,
  showChange,
  showSubmit,
  showApproval,
  load,
  openChange,
  submit,
  withdraw,
  approve,
  returnBack
} = useWageDetail();

const submittedAt = computed(() =>
  scheme.value?.events
    .filter(event => event.action === 'SUBMITTED')
    .map(event => event.created_at)
    .sort()
    .at(-1)
);

const headline = computed(() => {
  if (!scheme.value) return [];
  return [
    { label: '工价合计', value: formatWageMoney(scheme.value.declared_total) },
    { label: '类型', value: schemeType(scheme.value) },
    { label: '申请人', value: scheme.value.created_by || '—' },
    { label: '提交时间', value: formatDateTime(submittedAt.value) }
  ];
});

const facts = computed(() => {
  const current = scheme.value;
  if (!current) return [];
  return [
    { label: '生产任务单', value: current.production_task.task_number },
    { label: '产品名称', value: current.product.name },
    { label: '产品编号', value: current.product.number },
    { label: '规格', value: current.product.specification },
    { label: '生产车间', value: current.workshop.name },
    { label: '所属工艺', value: craftNames(current) },
    {
      label: current.workshop.name === '金工车间' ? '工序品名' : '工价方案',
      value: current.operation_product_name
    },
    { label: '备注', value: current.remark }
  ];
});

const backToList = () => router.push({ name: 'wage-schemes' });
const openPendingChange = (id: string) => router.push({ name: 'wage-schemes', query: { detail: id } });

onMounted(load);
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="工价方案加载失败" @retry="load">
    <section v-if="scheme" class="h-full flex-col gap-12px overflow-auto" aria-label="工价方案审批">
      <DetailHeader
        class="sticky top-0 z-10"
        :title="`工价方案 ${scheme.scheme_number}`"
        :status="{ label: wageStatusText(scheme), tone: wageStatusTone[scheme.status] }"
        :facts="headline"
      >
        <template #actions>
          <ElButton @click="backToList">返回列表</ElButton>
          <ElButton v-if="scheme.pending_change_id" @click="openPendingChange(scheme.pending_change_id)">
            查看待处理变更
          </ElButton>
          <ElButton v-if="showWithdraw" :loading="acting" @click="withdraw">修改</ElButton>
          <ElButton v-if="showEdit" @click="openChange(scheme.id)">编辑</ElButton>
          <ElButton v-if="showChange" @click="openChange(scheme.id)">变更工价</ElButton>
          <ElButton v-if="showSubmit" type="primary" :loading="acting" @click="submit">提交</ElButton>
          <template v-if="showApproval">
            <ElButton :loading="acting" @click="returnBack">退回</ElButton>
            <ElButton type="primary" :loading="acting" @click="approve">批准</ElButton>
          </template>
        </template>
      </DetailHeader>

      <PagePanel title="基本信息">
        <dl class="scheme-facts">
          <div v-for="fact in facts" :key="fact.label" class="min-w-0 flex gap-12px">
            <dt class="w-72px shrink-0 text-secondary">{{ fact.label }}</dt>
            <dd class="min-w-0 flex-1 whitespace-pre-wrap break-words">{{ fact.value || '—' }}</dd>
          </div>
        </dl>
      </PagePanel>

      <PagePanel title="工价明细" :note="`${scheme.lines.length} 条`" flush><LineTable :scheme="scheme" /></PagePanel>

      <PagePanel title="申请与审批记录" flush>
        <ElTable :data="scheme.events">
          <ElTableColumn label="时间" width="160">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </ElTableColumn>
          <ElTableColumn prop="action_display" label="动作" width="120" />
          <ElTableColumn prop="actor" label="操作人" width="140" />
          <ElTableColumn label="意见" min-width="240">
            <template #default="{ row }">{{ row.comment || '—' }}</template>
          </ElTableColumn>
          <template #empty>暂无操作记录</template>
        </ElTable>
      </PagePanel>
    </section>
    <template #actions><ElButton @click="backToList">返回列表</ElButton></template>
  </PageState>
</template>

<style scoped lang="scss">
.scheme-facts {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px 24px;
}
</style>
