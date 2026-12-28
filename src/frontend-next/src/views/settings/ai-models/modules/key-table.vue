<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { AiKey } from '@/types/outreach';
import { LOW_BALANCE, keyErrorLabel, money } from '../model-display';
import type { ModelKeysState } from '../use-model-keys';
import type { ModelSettingsState } from '../use-model-settings';

const props = defineProps<{ state: ModelSettingsState; keysState: ModelKeysState }>();
const { canEdit, settings, testing, runTest } = props.state;
const { balances, provider, keyBusy, keys, firstActiveId, changeKey, rename, removeKey, openKeyDialog } =
  props.keysState;

const isDeepseek = computed(() => provider.value === 'deepseek');
/** 企业智能体还在沿用获客的、或者还没换到这一家时，Key 加了也没在用 */
const serving = computed(() =>
  isDeepseek.value
    ? settings.value?.provider === 'deepseek' ||
      [settings.value?.write_provider, settings.value?.search_provider].includes('deepseek')
    : settings.value?.provider !== 'deepseek' && settings.value?.own_connection !== false
);
const inUse = (row: AiKey) => row.id === firstActiveId.value && serving.value;

type ActionKey = 'test' | 'primary' | 'balance' | 'replace' | 'rename' | 'delete';

function rowActions(row: AiKey): Array<RowAction<ActionKey>> {
  const disabled = keyBusy.value === row.id;
  const actions: Array<RowAction<ActionKey>> = [
    { key: 'test', label: testing.value === row.id ? '测试中' : '测试', disabled: Boolean(testing.value) }
  ];
  if (row.id !== keys.value[0]?.id) actions.push({ key: 'primary', label: '设为首选', disabled });
  // DeepSeek 的余额自己会查，不用抄
  if (!isDeepseek.value) actions.push({ key: 'balance', label: '记录余额', disabled });
  actions.push(
    { key: 'replace', label: '换 Key', disabled },
    { key: 'rename', label: '改名', disabled },
    { key: 'delete', label: '删除', danger: true, divided: true, disabled }
  );
  return actions;
}

const handlers: Record<ActionKey, (row: AiKey) => unknown> = {
  test: row => runTest(row.id),
  primary: row => changeKey(row, { make_primary: true }, '已设为首选'),
  balance: row => openKeyDialog('balance', row),
  replace: row => openKeyDialog('replace', row),
  rename,
  delete: removeKey
};

function toggle(row: AiKey, value: unknown) {
  changeKey(row, { is_active: Boolean(value) }, value ? '已启用' : '已停用');
}

/** 查回来的像 ¥366.02；美元账号不比，免得拿错数 */
const isLow = (balance: string) => balance.startsWith('¥') && Number(balance.slice(1)) < LOW_BALANCE;

function balanceNote(row: AiKey) {
  const recorded = `${formatDateTime(row.balance_recorded_at)} 记录 ${money(row.balance_cny)}（$${Number(row.balance_usd).toFixed(2)}）`;
  return `${recorded}，之后花了 ${money(row.spent_since_balance_cny)}`;
}
</script>

<template>
  <ElTable
    :data="keys"
    row-key="id"
    :empty-text="settings?.env_key_available ? '目前用服务器环境变量里的 Key' : '还没有 Key'"
  >
    <ElTableColumn label="名称" min-width="180">
      <template #default="{ row }">
        <strong class="mr-8px font-500">{{ row.name }}</strong>
        <StatusTag v-if="inUse(row)" label="正在用" tone="done" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="Key" width="130" show-overflow-tooltip>
      <template #default="{ row }">
        <code class="text-12px">{{ row.hint }}</code>
      </template>
    </ElTableColumn>
    <ElTableColumn label="启用" width="190">
      <template #default="{ row }">
        <div class="flex-y-center gap-8px">
          <ElSwitch
            size="small"
            :aria-label="`启用 ${row.name}`"
            :model-value="row.is_active"
            :disabled="!canEdit || keyBusy === row.id"
            @change="toggle(row, $event)"
          />
          <ElTooltip v-if="row.last_error_code" :content="`${formatDateTime(row.last_error_at)} 出错`">
            <span><StatusTag :label="keyErrorLabel(row.last_error_code)" tone="danger" /></span>
          </ElTooltip>
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="最近使用" width="144">
      <template #default="{ row }">{{ formatDateTime(row.last_used_at) }}</template>
    </ElTableColumn>
    <ElTableColumn label="30 天调用" prop="calls_30d" width="96" align="right" />
    <ElTableColumn label="累计花费" width="110" align="right">
      <template #default="{ row }">{{ money(row.cost_cny) }}</template>
    </ElTableColumn>
    <ElTableColumn label="余额" width="130" align="right">
      <template #default="{ row }">
        <template v-if="isDeepseek">
          <span v-if="balances[row.id] === undefined" class="text-secondary">正在查</span>
          <strong v-else-if="balances[row.id]" class="font-600" :class="{ 'text-danger': isLow(balances[row.id]) }">
            {{ balances[row.id] }}
          </strong>
          <span v-else class="text-secondary">查不到</span>
        </template>
        <ElTooltip v-else-if="row.balance_usd !== null" :content="balanceNote(row)">
          <strong class="font-600" :class="{ 'text-danger': (row.remaining_cny ?? 0) < LOW_BALANCE }">
            约 {{ money(row.remaining_cny) }}
          </strong>
        </ElTooltip>
        <ElButton v-else-if="canEdit" link type="primary" @click="openKeyDialog('balance', row)">记录余额</ElButton>
        <template v-else>—</template>
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="canEdit" label="操作" width="136" fixed="right">
      <template #default="{ row }">
        <RowActions
          :label="`选择 ${row.name} 的操作`"
          :actions="rowActions(row)"
          @select="handlers[$event as ActionKey](row)"
        />
      </template>
    </ElTableColumn>
  </ElTable>
</template>
