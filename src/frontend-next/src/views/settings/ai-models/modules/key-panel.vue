<script setup lang="ts">
import { computed } from 'vue';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { formatDateTime } from '@/utils/format';
import PagePanel from '@/components/page/page-panel.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { AiKey } from '@/types/outreach';
import { LOW_BALANCE, keyErrorLabel, money, providerName, testLine } from '../model-display';
import type { AiModelsState, ModelModule } from '../use-ai-models';
import { useKeyDialog } from '../use-key-dialog';
import KeyDialog from './key-dialog.vue';

/** 所有 Key 一张表：哪家的、给谁用。看不到的那个模块，它的 Key 也不会出现 */
const props = defineProps<{ state: AiModelsState }>();
const { modules, editable, testing, keyTest, testKey, inUse } = props.state;
const dialog = useKeyDialog(() => editable);

interface Row {
  id: string;
  module: ModelModule;
  key: AiKey;
}
const rows = computed<Row[]>(() =>
  modules.flatMap(module => module.keys.keys.value.map(key => ({ id: `${module.key}-${key.id}`, module, key })))
);
const refreshing = computed(() => modules.some(item => item.state.loading.value));
const usesEnvKey = computed(() => modules.some(item => item.state.settings.value?.env_key_available));
const busy = ({ module, key }: Row) => module.keys.keyBusy.value === key.id;
const tested = computed(() => {
  const found = keyTest.value;
  const row = found && rows.value.find(item => item.key.id === found.id && item.module.key === found.module);
  if (!found || !row) return null;
  const title = found.result.ok ? testLine(found.result) : `「${row.key.name}」${found.result.error}`;
  return { ok: found.result.ok, title, reply: found.result.reply };
});

type ActionKey = 'test' | 'primary' | 'balance' | 'replace' | 'rename' | 'delete';

function rowActions(row: Row): Array<RowAction<ActionKey>> {
  const { module, key } = row;
  const disabled = busy(row);
  const actions: Array<RowAction<ActionKey>> = [
    { key: 'test', label: testing.value === key.id ? '测试中' : '测试', disabled: Boolean(testing.value) }
  ];
  if (module.keys.keysOf(key.provider)[0]?.id !== key.id) actions.push({ key: 'primary', label: '设为首选', disabled });
  // DeepSeek 的余额自己会查，不用抄
  if (key.provider !== 'deepseek') actions.push({ key: 'balance', label: '记录余额', disabled });
  actions.push(
    { key: 'replace', label: '换 Key', disabled },
    { key: 'rename', label: '改名', disabled },
    { key: 'delete', label: '删除', danger: true, divided: true, disabled }
  );
  return actions;
}

const handlers: Record<ActionKey, (row: Row) => unknown> = {
  test: ({ module, key }) => testKey(module, key),
  primary: ({ module, key }) => module.keys.changeKey(key, { make_primary: true }, '已设为首选'),
  balance: ({ module, key }) => dialog.open('balance', module, key),
  replace: ({ module, key }) => dialog.open('replace', module, key),
  rename: ({ module, key }) => module.keys.rename(key),
  delete: ({ module, key }) => module.keys.removeKey(key)
};

function toggle({ module, key }: Row, value: unknown) {
  module.keys.changeKey(key, { is_active: Boolean(value) }, value ? '已启用' : '已停用');
}

const balanceOf = ({ module, key }: Row) => module.keys.balances[key.id];
/** 查回来的像 ¥366.02；美元账号不比，免得拿错数 */
const isLow = (balance: string) => balance.startsWith('¥') && Number(balance.slice(1)) < LOW_BALANCE;

function balanceNote(row: AiKey) {
  const recorded = `${formatDateTime(row.balance_recorded_at)} 记录 ${money(row.balance_cny)}（$${Number(row.balance_usd).toFixed(2)}）`;
  return `${recorded}，之后花了 ${money(row.spent_since_balance_cny)}`;
}

const refresh = () => modules.forEach(item => item.state.load(true));
</script>

<template>
  <PagePanel title="Key 和余额" flush>
    <template #actions>
      <ElButton :icon="Refresh" :loading="refreshing" @click="refresh">刷新</ElButton>
      <ElButton v-if="editable.length" type="primary" plain :icon="Plus" @click="dialog.open('add', editable[0])">
        添加 Key
      </ElButton>
    </template>
    <div v-if="tested" class="px-16px py-12px">
      <ElAlert
        data-testid="test-result"
        :type="tested.ok ? 'success' : 'warning'"
        show-icon
        :closable="false"
        :title="tested.title"
      >
        <p v-if="tested.reply">回答：{{ tested.reply }}</p>
      </ElAlert>
    </div>
    <ElTable :data="rows" row-key="id" :empty-text="usesEnvKey ? '目前用服务器环境变量里的 Key' : '还没有 Key'">
      <ElTableColumn label="名称" min-width="190">
        <template #default="{ row }">
          <strong class="mr-8px font-500">{{ row.key.name }}</strong>
          <StatusTag v-if="inUse(row.module, row.key)" label="正在用" tone="done" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="哪家" width="116">
        <template #default="{ row }">{{ providerName(row.key.provider) }}</template>
      </ElTableColumn>
      <ElTableColumn label="给谁用" width="122">
        <template #default="{ row }">{{ row.module.title }}</template>
      </ElTableColumn>
      <ElTableColumn label="余额" width="130" align="right">
        <template #default="{ row }">
          <template v-if="row.key.provider === 'deepseek'">
            <span v-if="balanceOf(row) === undefined" class="text-secondary">正在查</span>
            <strong v-else-if="balanceOf(row)" class="font-600" :class="{ 'text-danger': isLow(balanceOf(row)) }">
              {{ balanceOf(row) }}
            </strong>
            <span v-else class="text-secondary">查不到</span>
          </template>
          <ElTooltip v-else-if="row.key.balance_usd !== null" :content="balanceNote(row.key)">
            <strong class="font-600" :class="{ 'text-danger': (row.key.remaining_cny ?? 0) < LOW_BALANCE }">
              约 {{ money(row.key.remaining_cny) }}
            </strong>
          </ElTooltip>
          <ElButton v-else-if="row.module.canEdit" link type="primary" @click="handlers.balance(row)">
            记录余额
          </ElButton>
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="启用" width="190">
        <template #default="{ row }">
          <div class="flex-y-center gap-8px">
            <ElSwitch
              size="small"
              :aria-label="`启用 ${row.key.name}`"
              :model-value="row.key.is_active"
              :disabled="!row.module.canEdit || busy(row)"
              @change="toggle(row, $event)"
            />
            <ElTooltip v-if="row.key.last_error_code" :content="`${formatDateTime(row.key.last_error_at)} 出错`">
              <span><StatusTag :label="keyErrorLabel(row.key.last_error_code)" tone="danger" /></span>
            </ElTooltip>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="Key" width="130" show-overflow-tooltip>
        <template #default="{ row }">
          <code class="text-12px">{{ row.key.hint }}</code>
        </template>
      </ElTableColumn>
      <ElTableColumn label="最近使用" width="176">
        <template #default="{ row }">{{ formatDateTime(row.key.last_used_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="30 天调用" prop="key.calls_30d" width="110" align="right" />
      <ElTableColumn label="累计花费" width="116" align="right">
        <template #default="{ row }">{{ money(row.key.cost_cny) }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="editable.length" label="操作" width="136" fixed="right">
        <template #default="{ row }">
          <RowActions
            v-if="row.module.canEdit"
            :label="`选择 ${row.key.name} 的操作`"
            :actions="rowActions(row)"
            @select="handlers[$event as ActionKey](row)"
          />
        </template>
      </ElTableColumn>
    </ElTable>
    <KeyDialog v-if="editable.length" :state="dialog" :modules="editable" />
  </PagePanel>
</template>
