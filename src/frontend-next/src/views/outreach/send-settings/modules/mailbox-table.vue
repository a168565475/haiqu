<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import type { SendChannel, SendingMailbox } from '@/types/outreach';
import { CHANNELS, channelLabel } from '../mailbox-form';
import type { SendSettings } from '../use-send-settings';

const props = defineProps<{ state: SendSettings }>();
const emit = defineEmits<{ edit: [mailbox: SendingMailbox] }>();
const { page, canEditMailbox, mailboxBusy, changeMailbox } = props.state;

const isAdmin = computed(() => Boolean(page.value?.is_admin));
const mailboxCap = computed(() => page.value?.settings.mailbox_daily_cap ?? Infinity);

function changeChannel(row: SendingMailbox, value: SendChannel) {
  if (value !== row.send_channel) changeMailbox(row, { send_channel: value });
}

function changeLimit(row: SendingMailbox, value: number | undefined) {
  if (value && value !== row.daily_limit) changeMailbox(row, { daily_limit: value });
}

function receiveText(row: SendingMailbox) {
  if (!row.imap_enabled) return { text: '没开', class: 'text-secondary' };
  if (row.imap_error_code) return { text: `出错：${row.imap_error_code}`, class: 'text-danger' };
  if (row.imap_checked_at) return { text: `正常 · ${formatDateTime(row.imap_checked_at)}`, class: '' };
  return { text: '等待第一次读信', class: 'text-secondary' };
}
</script>

<template>
  <ElTable :data="page?.mailboxes || []" row-key="id" empty-text="还没有发件地址">
    <ElTableColumn label="发件地址" min-width="190">
      <template #default="{ row }"><TitleCell :title="row.email_address" :note="row.display_name" /></template>
    </ElTableColumn>
    <ElTableColumn label="发信方式" width="124">
      <template #default="{ row }">
        <ElSelect
          v-if="isAdmin"
          :model-value="row.send_channel"
          size="small"
          aria-label="发信方式"
          :disabled="mailboxBusy === row.id"
          @change="changeChannel(row, $event)"
        >
          <ElOption v-for="item in CHANNELS" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <template v-else>{{ channelLabel(row.send_channel) }}</template>
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="isAdmin" label="负责人" width="84" show-overflow-tooltip>
      <template #default="{ row }">{{ row.owner_name || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="发信服务器" prop="smtp_host" min-width="150" show-overflow-tooltip />
    <ElTableColumn label="今天已发" prop="sent_today" width="80" align="right" />
    <ElTableColumn label="每天上限" width="128">
      <template #default="{ row }">
        <ElInputNumber
          class="w-104px!"
          size="small"
          aria-label="每天上限"
          :model-value="Math.min(row.daily_limit, mailboxCap)"
          :min="1"
          :max="mailboxCap"
          :disabled="!canEditMailbox || mailboxBusy === row.id"
          @change="changeLimit(row, $event)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="136">
      <template #default="{ row }">
        <div v-if="row.paused_at" class="flex-y-center gap-8px">
          <ElTooltip :content="row.pause_reason" placement="top">
            <span><StatusTag label="已暂停" tone="danger" /></span>
          </ElTooltip>
          <ElButton
            v-if="canEditMailbox"
            link
            type="primary"
            :loading="mailboxBusy === row.id"
            @click="changeMailbox(row, { resume: true })"
          >
            恢复
          </ElButton>
        </div>
        <StatusTag v-else-if="row.is_active" label="正常" tone="done" />
        <StatusTag v-else label="未启用" tone="neutral" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="启用" width="68">
      <template #default="{ row }">
        <ElSwitch
          aria-label="启用"
          :model-value="row.is_active"
          :loading="mailboxBusy === row.id"
          :disabled="!canEditMailbox"
          @change="changeMailbox(row, { is_active: Boolean($event) })"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="收信" min-width="180">
      <template #default="{ row }">
        <span :class="receiveText(row).class" :title="row.imap_error_detail">{{ receiveText(row).text }}</span>
        <div v-if="!row.use_for_sending" class="text-12px text-secondary">只收信，不用来发信</div>
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="canEditMailbox" label="操作" width="76" fixed="right">
      <template #default="{ row }">
        <ElButton size="small" type="primary" plain @click="emit('edit', row)">设置</ElButton>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
