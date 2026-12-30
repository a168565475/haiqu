<script setup lang="ts">
import { computed, ref } from 'vue';
import { Download, Printer } from '@element-plus/icons-vue';
import { formatDateTime } from '@/utils/format';
import type { ApprovalSlip } from '@/types/approvalPrint';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import { useAuthStore } from '@/stores/auth';
import { shanghaiDate } from '@/views/attendance/attendancePresentation';
import ListNotice from '../shared/list-notice.vue';
import NoAccess from '../shared/no-access.vue';
import { MAX_DAYS, useApprovals } from './use-approvals';

const auth = useAuthStore();
const canPrint = computed(
  () => auth.identityReady && (auth.user?.is_superuser === true || auth.hasPermission('wecom.print_approval'))
);
const {
  dates,
  type,
  status,
  printed,
  keyword,
  rows,
  selected,
  loading,
  syncing,
  error,
  syncError,
  withFiles,
  limit,
  printing,
  printError,
  filtered,
  load,
  clearFilters,
  reset,
  print,
  exporting,
  exportRows
} = useApprovals(canPrint);

const ready = computed(() => !loading.value && selected.value.length > 0 && selected.value.length <= limit.value);

/** 选了一头以后，另一头只能在 31 天以内 */
const picked = ref<Date>();
function unavailable(day: Date) {
  if (shanghaiDate(day) > shanghaiDate()) return true;
  return Boolean(picked.value) && Math.abs(day.getTime() - picked.value!.getTime()) > (MAX_DAYS - 1) * 86400000;
}
function onPick([from, to]: [Date, Date | null]) {
  picked.value = to ? undefined : from;
}

const types = ['报销', '付款', '零星采购', '采购', '借款'];
const statuses: Record<string, StatusTone> = {
  审批中: 'waiting',
  已通过: 'done',
  已支付: 'done',
  已驳回: 'danger',
  已撤销: 'neutral',
  通过后撤销: 'danger',
  已删除: 'neutral'
};
const canChoose = (row: ApprovalSlip) => row.printable;

const monthStart = (offset: number) => {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth() + offset, 1);
};
const shortcuts = [
  { text: '本月', value: () => [monthStart(0), new Date()] },
  { text: '上月', value: () => [monthStart(-1), new Date(monthStart(0).getTime() - 86400000)] }
];

const time = (seconds: number | null) => (seconds ? formatDateTime(new Date(seconds * 1000).toISOString()) : '—');
const money = (amount: string | null) =>
  amount === null ? '—' : Number(amount).toLocaleString('zh-CN', { minimumFractionDigits: 2 });
</script>

<template>
  <NoAccess v-if="!canPrint" message="无权打印审批单。" />
  <ListPage v-else title="审批单打印">
    <template #filters>
      <ListFilters label="审批单筛选" @search="load" @reset="reset">
        <ElDatePicker
          v-model="dates"
          class="!w-260px !flex-none"
          aria-label="提交日期范围"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="提交开始"
          end-placeholder="提交结束"
          range-separator="至"
          :clearable="false"
          :editable="false"
          :disabled-date="unavailable"
          :shortcuts="shortcuts"
          @calendar-change="onPick"
          @visible-change="picked = undefined"
        />
        <ElSelect v-model="type" aria-label="审批类型" :empty-values="[null, undefined]">
          <ElOption value="" label="全部类型" />
          <ElOption v-for="name in types" :key="name" :value="name" :label="name" />
        </ElSelect>
        <ElSelect v-model="status" aria-label="审批状态" :empty-values="[null, undefined]">
          <ElOption value="" label="全部审批状态" />
          <ElOption v-for="(_, name) in statuses" :key="name" :value="name" :label="name" />
        </ElSelect>
        <ElSelect v-model="printed" aria-label="打印情况" :empty-values="[null, undefined]">
          <ElOption value="" label="全部打印情况" />
          <ElOption value="no" label="未打印" />
          <ElOption value="yes" label="已打印" />
        </ElSelect>
        <ListSearch v-model="keyword" label="搜索审批单" placeholder="审批编号、申请人、事由" />
      </ListFilters>
    </template>
    <template #actions>
      <span v-if="syncing && !loading" class="self-center text-secondary" role="status">正在更新…</span>
      <ElButton :icon="Download" :loading="exporting" :disabled="syncing || !rows.length" @click="exportRows">
        导出 Excel
      </ElButton>
      <ElCheckbox v-model="withFiles" class="!mr-0">附件一起打</ElCheckbox>
      <ElButton
        type="primary"
        :icon="Printer"
        :loading="printing"
        :disabled="!ready"
        :title="selected.length > limit ? `一次最多打印 ${limit} 张` : undefined"
        @click="print"
      >
        打印（{{ selected.length }}）
      </ElButton>
    </template>
    <template #notice>
      <ListNotice :message="syncError" retry-text="重新更新" @retry="load" />
      <ListNotice :message="printError" retry-text="重新打印" @retry="print" />
    </template>

    <ListTable
      whole
      :rows="rows"
      :total="rows.length"
      :page="1"
      :page-size="rows.length"
      :loading="loading"
      :error="error"
      error-title="审批单读取失败"
      aria-label="审批单"
      @retry="load"
      @selection-change="selected = $event"
    >
      <ElTableColumn type="selection" width="48" align="center" fixed="left" :selectable="canChoose" />
      <ElTableColumn prop="id" label="审批编号" width="136" />
      <ElTableColumn prop="type" label="类型" width="88" />
      <ElTableColumn prop="applicant" label="申请人" width="96" show-overflow-tooltip />
      <ElTableColumn prop="department" label="部门" min-width="140" show-overflow-tooltip />
      <ElTableColumn label="事由" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">{{ row.reason || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="金额" width="120" align="right">
        <template #default="{ row }">{{ money(row.amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="附件" width="64" align="right">
        <template #default="{ row }">{{ row.attachments || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="审批状态" width="104">
        <template #default="{ row }">
          <StatusTag :tone="statuses[row.status] ?? 'neutral'" :label="row.status" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="提交时间" width="144">
        <template #default="{ row }">{{ time(row.submitted_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="通过时间" width="144">
        <template #default="{ row }">{{ time(row.passed_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="打印情况" width="96">
        <template #default="{ row }">
          <template v-if="!row.printable">—</template>
          <StatusTag
            v-else
            :tone="row.printed_at ? 'done' : 'neutral'"
            :label="row.printed_at ? '已打印' : '未打印'"
            :title="row.printed_at ? `${row.printed_by} ${formatDateTime(row.printed_at)}` : undefined"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ filtered ? '没有匹配的审批单' : '这几天没有审批单' }}</strong>
        <ElButton v-if="filtered" @click="clearFilters">清除筛选</ElButton>
      </template>
    </ListTable>
  </ListPage>
</template>
