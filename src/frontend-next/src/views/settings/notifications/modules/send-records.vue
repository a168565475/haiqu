<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import FactList from '@/components/page/fact-list.vue';
import type { NotificationChannelStatus, NotificationSendRecord } from '@/types/notifications';
import { contentSummary, formatSecond, recordStatuses, sourceLabels } from '../record-text';
import { RECORD_PAGE_SIZE, useSendRecords } from '../use-send-records';

const {
  sources,
  source,
  status,
  statusOptions,
  rows,
  count,
  page,
  loading,
  loadError,
  forbidden,
  allowed,
  selected,
  detailVisible,
  loadRecords,
  selectSource,
  openDetail
} = useSendRecords();

const statusOf = (value: NotificationChannelStatus) => recordStatuses[value];
const eventName = (row: NotificationSendRecord) => row.event_name || sourceLabels[row.source];
const facts = computed(() => {
  const row = selected.value;
  if (!row) return [];
  return [
    { label: '接收人', value: row.recipient_name || '接收人未知' },
    { label: '记录来源', value: sourceLabels[row.source] },
    { label: '业务环节', value: eventName(row) },
    { label: '发送时间', value: formatSecond(row.sent_at, '未发送') },
    { label: '发送结果', value: recordStatuses[row.status].label },
    { label: '尝试次数', value: String(row.attempt_count) },
    { label: '记录时间', value: formatSecond(row.created_at) },
    { label: '处理完成时间', value: formatSecond(row.finished_at) },
    ...(row.error_code ? [{ label: '失败／跳过原因', value: row.error_code }] : [])
  ];
});
</script>

<template>
  <section class="flex-col gap-12px" aria-label="发送记录" :aria-busy="loading">
    <div v-if="sources.length" class="flex-y-center flex-wrap gap-12px">
      <div class="flex gap-8px" role="group" aria-label="发送记录来源">
        <ElButton
          v-for="item in sources"
          :key="item.value"
          class="ml-0!"
          :type="source === item.value ? 'primary' : 'default'"
          :plain="source === item.value"
          :aria-pressed="source === item.value"
          :data-record-source="item.value"
          @click="selectSource(item.value)"
        >
          {{ item.label }}
        </ElButton>
      </div>
      <ElSelect
        v-model="status"
        class="w-160px!"
        :disabled="forbidden"
        :empty-values="[null, undefined]"
        placeholder="全部结果"
        aria-label="发送结果筛选"
      >
        <ElOption value="" label="全部结果" />
        <ElOption v-for="value in statusOptions" :key="value" :value="value" :label="statusOf(value).label" />
      </ElSelect>
      <ElButton :disabled="loading || forbidden" @click="loadRecords(page)">刷新</ElButton>
    </div>
    <p class="text-secondary">
      企业微信已受理不等于送达或已读。历史记录按已保存的内容快照展示，缺失内容无法还原。
      <template v-if="source === 'RULE_PREVIEW'">规则试发仅显示当前账号的记录。</template>
    </p>

    <p v-if="!sources.length" class="p-32px text-center text-secondary">当前账号没有发送记录查看权限。</p>
    <p v-else-if="loading" class="p-32px text-center text-secondary" role="status">正在读取发送记录…</p>
    <div v-else-if="loadError" class="flex-col-center gap-12px p-32px" role="alert">
      <p>{{ loadError }}</p>
      <ElButton v-if="!forbidden" @click="loadRecords(page)">重新加载</ElButton>
    </div>
    <template v-else>
      <ElTable :data="rows" row-key="id" max-height="520">
        <ElTableColumn label="接收人" width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ row.recipient_name || '接收人未知' }}</template>
        </ElTableColumn>
        <ElTableColumn label="业务环节" width="170" show-overflow-tooltip>
          <template #default="{ row }">{{ eventName(row) }}</template>
        </ElTableColumn>
        <ElTableColumn label="发送内容" min-width="280" show-overflow-tooltip>
          <template #default="{ row }">{{ contentSummary(row) }}</template>
        </ElTableColumn>
        <ElTableColumn label="发送时间" width="170">
          <template #default="{ row }">
            <time :datetime="row.sent_at || undefined">{{ formatSecond(row.sent_at, '未发送') }}</time>
          </template>
        </ElTableColumn>
        <ElTableColumn label="发送结果" width="140">
          <template #default="{ row }"><StatusTag v-bind="statusOf(row.status)" /></template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="100" fixed="right">
          <template #default="{ row }">
            <RowActions
              :label="`${row.recipient_name || '该接收人'}发送记录操作`"
              :actions="[{ key: 'detail', label: '查看全文' }]"
              @select="openDetail(row)"
            />
          </template>
        </ElTableColumn>
        <template #empty>
          {{ count ? '此页暂无发送记录，请返回上一页。' : '暂无符合条件的发送记录。' }}
        </template>
      </ElTable>
      <footer v-if="count !== null" class="flex-y-center justify-between">
        <span class="text-secondary">共 {{ count }} 条</span>
        <ElPagination
          :current-page="page"
          :page-size="RECORD_PAGE_SIZE"
          :total="count"
          :pager-count="5"
          layout="prev, pager, next"
          @current-change="loadRecords"
        />
      </footer>
    </template>

    <AppWindowDialog
      v-if="allowed && !forbidden"
      v-model="detailVisible"
      title="发送详情"
      :width="720"
      :min-width="280"
      :minimizable="false"
      destroy-on-close
      @closed="selected = undefined"
    >
      <template v-if="selected">
        <FactList :facts="facts" :label-width="110" />
        <section class="record-content mt-16px" aria-label="完整发送内容">
          <h2 class="mb-4px text-14px font-600">{{ selected.title || '发送内容' }}</h2>
          <p>{{ selected.body || '未保存发送正文。' }}</p>
        </section>
      </template>
      <template #footer><ElButton @click="detailVisible = false">关闭</ElButton></template>
    </AppWindowDialog>
  </section>
</template>

<style scoped lang="scss">
.record-content {
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-subtle);
  line-height: 22px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
