<script setup lang="ts">
import { Plus } from '@element-plus/icons-vue';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { SearchChannel } from '@/types/outreach';
import { channelCost, channelState } from '../search-display';
import type { useSearchChannels } from '../use-search-channels';
import { useSearchPageContext } from '../use-search-page';

const props = defineProps<{ channels: ReturnType<typeof useSearchChannels> }>();
const visible = defineModel<boolean>({ required: true });
const { page, busy } = useSearchPageContext();
const { openChannel, testChannel, changeChannel, removeChannel } = props.channels;

type ActionKey = 'edit' | 'test' | 'resume' | 'delete';

function actions(channel: SearchChannel): Array<RowAction<ActionKey>> {
  const items: Array<RowAction<ActionKey>> = [{ key: 'edit', label: '设置' }];
  if (channel.state === 'PAUSED') items.push({ key: 'resume', label: '恢复' });
  if (channel.automated) {
    const testing = busy.value === `test-${channel.id}`;
    items.push({ key: 'test', label: testing ? '测试中…' : '测试', disabled: testing });
  }
  if (!channel.is_builtin) items.push({ key: 'delete', label: '删除', danger: true, divided: true });
  return items;
}

function runAction(key: ActionKey, channel: SearchChannel) {
  if (key === 'edit') openChannel(channel);
  else if (key === 'test') testChannel(channel);
  else if (key === 'resume') changeChannel(channel, { resume: true });
  else removeChannel(channel);
}

const usageText = (used: number, limit: number) => `${used} / ${limit || '不限'}`;
</script>

<template>
  <AppWindowDialog v-model="visible" title="渠道" :width="1200">
    <header class="mb-12px flex-y-center justify-between">
      <span class="text-secondary">开着的渠道才会用来找客户、查联系人</span>
      <ElButton :icon="Plus" @click="openChannel(null)">添加渠道</ElButton>
    </header>
    <ElTable :data="page?.channels ?? []" row-key="id">
      <ElTableColumn label="渠道" min-width="140">
        <template #default="{ row }">
          <a v-if="row.url" class="text-primary" :href="row.url" target="_blank" rel="noopener noreferrer">
            {{ row.name }}
          </a>
          <template v-else>{{ row.name }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="类型" width="84" prop="kind_label" />
      <ElTableColumn label="状态" min-width="150">
        <template #default="{ row }">
          <StatusTag v-bind="channelState(row.state)" />
          <span v-if="row.state_reason" class="ml-6px text-12px text-secondary">{{ row.state_reason }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="今天次数" width="88" align="right">
        <template #default="{ row }">
          {{ row.automated ? usageText(row.usage.today, row.daily_limit) : '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="本月次数" width="96" align="right">
        <template #default="{ row }">
          {{ row.automated ? usageText(row.usage.month, row.monthly_limit) : '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="本月花费" width="80" align="right">
        <template #default="{ row }">{{ channelCost(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="来源公司" width="80" align="right" prop="companies" />
      <ElTableColumn label="其中 A·B 级" width="100" align="right" prop="companies_good" />
      <ElTableColumn label="最近成功" width="140">
        <template #default="{ row }">
          <template v-if="row.automated">{{ formatDateTime(row.last_ok_at) }}</template>
          <ElTooltip v-if="row.last_error" :content="row.last_error" placement="top">
            <span class="ml-6px cursor-help text-danger underline underline-dashed">出错</span>
          </ElTooltip>
        </template>
      </ElTableColumn>
      <ElTableColumn label="启用" width="60">
        <template #default="{ row }">
          <ElSwitch
            :model-value="row.is_enabled"
            :aria-label="`启用 ${row.name}`"
            :loading="busy === row.id"
            @change="changeChannel(row, { is_enabled: Boolean($event) })"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="128" fixed="right" align="center">
        <template #default="{ row }">
          <RowActions :label="`${row.name} 的操作`" :actions="actions(row)" @select="runAction($event, row)" />
        </template>
      </ElTableColumn>
    </ElTable>
  </AppWindowDialog>
</template>
