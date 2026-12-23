<script setup lang="ts">
import { Plus } from '@element-plus/icons-vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type { SearchChannel, XfindlyAccount } from '@/types/outreach';
import { quotaText } from '../search-display';
import { useSearchPageContext } from '../use-search-page';
import { useXfindly } from '../use-xfindly';

/** XFindly 的账号和自动查询上限：改了立即生效，不用点保存 */
defineProps<{ channel: SearchChannel | null }>();
const state = useSearchPageContext();
const { busy, owners } = state;
const { startXfindlyConnect, changeXfindlyOwner, changeAutoLimit, refreshXfindly, removeXfindly } = useXfindly(state);

function accountState(account: XfindlyAccount): { label: string; tone: StatusTone } {
  if (account.needs_reauth) return { label: '要重新连接', tone: 'danger' };
  return account.exhausted ? { label: '今天额度用完', tone: 'waiting' } : { label: '正常', tone: 'done' };
}
</script>

<template>
  <div class="mb-20px flex-col gap-20px">
    <section>
      <header class="mb-8px flex-y-center justify-between">
        <h3 class="font-600">XFindly 账号</h3>
        <ElButton
          size="small"
          type="primary"
          plain
          :icon="Plus"
          :loading="busy === 'xfindly-connect'"
          @click="startXfindlyConnect"
        >
          连接 XFindly 账号
        </ElButton>
      </header>
      <ElTable :data="channel?.accounts ?? []" row-key="id" empty-text="还没有连接账号">
        <ElTableColumn label="账号" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.label }}
            <span class="text-secondary">· {{ row.tenant_id }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="给谁用" width="160">
          <template #default="{ row }">
            <ElSelect
              :model-value="row.owner_id || ''"
              placeholder="公用"
              :disabled="busy === row.id"
              @change="changeXfindlyOwner(row, $event || null)"
            >
              <ElOption label="公用" value="" />
              <ElOption v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" />
            </ElSelect>
          </template>
        </ElTableColumn>
        <ElTableColumn label="今天剩余 / 上限" width="128" align="right">
          <template #default="{ row }">{{ quotaText(row) }}</template>
        </ElTableColumn>
        <ElTableColumn label="有效期至" width="108">
          <template #default="{ row }">{{ row.quota?.expires_at || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="状态" min-width="140">
          <template #default="{ row }">
            <StatusTag v-bind="accountState(row)" />
            <ElTooltip v-if="row.last_error" :content="row.last_error" placement="top">
              <span class="ml-6px cursor-help text-danger underline underline-dashed">出错</span>
            </ElTooltip>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="148" align="center">
          <template #default="{ row }">
            <div class="flex-x-center gap-8px">
              <ElButton
                v-if="row.needs_reauth"
                size="small"
                type="primary"
                plain
                :loading="busy === 'xfindly-connect'"
                @click="startXfindlyConnect"
              >
                重新连接
              </ElButton>
              <ElButton v-else size="small" :loading="busy === `refresh-${row.id}`" @click="refreshXfindly(row)">
                刷新
              </ElButton>
              <ElButton size="small" type="danger" plain :disabled="busy === row.id" @click="removeXfindly(row)">
                断开
              </ElButton>
            </div>
          </template>
        </ElTableColumn>
      </ElTable>
    </section>

    <section>
      <h3 class="mb-8px font-600">核验后自动查（A、B 级）</h3>
      <ElTable :data="channel?.auto_limits ?? []" row-key="employee_id" empty-text="没有业务员">
        <ElTableColumn label="业务员" min-width="140" prop="name" />
        <ElTableColumn label="每天最多（家）" width="150">
          <template #default="{ row }">
            <ElInputNumber
              :model-value="row.daily_limit"
              class="w-96px!"
              :aria-label="`${row.name} 每天最多`"
              :min="0"
              :max="1000"
              :controls="false"
              :disabled="busy === `auto-${row.employee_id}`"
              @change="changeAutoLimit(row, $event)"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="今天已查" width="96" align="right" prop="used_today" />
        <ElTableColumn label="排队中" width="88" align="right" prop="queued" />
      </ElTable>
    </section>
  </div>
</template>
