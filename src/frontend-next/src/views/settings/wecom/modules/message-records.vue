<script setup lang="ts">
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { WeComMessageAttempt } from '@/types/wecom';
import { attemptStatuses } from '../message-text';
import type { MessageRecords } from '../use-message-records';

const { records } = defineProps<{ records: MessageRecords }>();
const { attempts, recordCount, recordPage, recordPages, recordLoading, recordError, loadRecords } = records;
const statusOf = (attempt: WeComMessageAttempt) => attemptStatuses[attempt.status];
</script>

<template>
  <PagePanel class="message-records" title="最近发送记录" note="已受理不等于送达或已读" flush>
    <template #actions>
      <ElButton size="small" :disabled="recordLoading" @click="loadRecords(recordPage)">刷新记录</ElButton>
    </template>
    <p v-if="recordLoading" class="p-16px text-secondary" role="status">正在读取发送记录…</p>
    <ElAlert v-else-if="recordError" :title="recordError" type="error" :closable="false" show-icon />
    <p v-else-if="!attempts.length" class="p-16px text-secondary">
      <strong class="font-600">暂无发送记录</strong>
      ，首次测试后可在这里查看处理结果。
    </p>
    <ElTable v-else :data="attempts" row-key="id">
      <ElTableColumn prop="recipient_name" label="接收员工" width="120" />
      <ElTableColumn prop="template_name" label="模板" min-width="140" show-overflow-tooltip />
      <ElTableColumn label="发送时间" width="150">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="结果" width="140">
        <template #default="{ row }"><StatusTag class="attempt-status" v-bind="statusOf(row)" /></template>
      </ElTableColumn>
      <ElTableColumn prop="message" label="说明" min-width="220" show-overflow-tooltip />
    </ElTable>
    <footer v-if="recordCount > 20" class="record-pagination flex-y-center gap-12px px-16px py-10px">
      <span class="mr-auto text-secondary">共 {{ recordCount }} 条</span>
      <ElButton size="small" :disabled="recordLoading || recordPage <= 1" @click="loadRecords(recordPage - 1)">
        上一页
      </ElButton>
      <span>{{ recordPage }} / {{ recordPages }}</span>
      <ElButton
        size="small"
        :disabled="recordLoading || recordPage >= recordPages"
        @click="loadRecords(recordPage + 1)"
      >
        下一页
      </ElButton>
    </footer>
  </PagePanel>
</template>
