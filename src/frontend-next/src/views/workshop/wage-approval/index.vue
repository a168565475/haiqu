<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import { formatDateTime } from '@/utils/format';
import { plainPrice } from '@/utils/wage-total';
import { formatWageMoney } from '@/utils/wageMoney';
import PageState from '@/components/page/page-state.vue';
import type { WageSchemeLine } from '@/types/workshopReporting';
import { useWageApproval } from './use-wage-approval';

const { scheme, loading, loadError, load, acting, actionError, canDecide, result, approve, returnBack } =
  useWageApproval();

const lines = computed(() => scheme.value?.lines.filter(line => line.status === 'ACTIVE') ?? []);
const usesParts = computed(() =>
  ['METAL', 'CUTTING', 'SEWING'].includes(scheme.value?.scope_craft.plan_category ?? '')
);
const unit = computed(() => (usesParts.value ? '各工序单件合计' : '做一件合计'));

const lineNote = (line: WageSchemeLine) =>
  [
    usesParts.value && (line.display_label || line.display_name),
    line.production_description,
    line.previous_price && `以前 ${plainPrice(line.previous_price)}`,
    line.note
  ]
    .filter(Boolean)
    .join(' · ');

/** 送审以来走到哪一步；退回的带上原因 */
const history = computed(() =>
  (scheme.value?.events ?? [])
    .filter(event => ['SUBMITTED', 'FORWARDED', 'APPROVED', 'RETURNED', 'WITHDRAWN'].includes(event.action))
    .map(event => ({
      id: event.id,
      text: `${event.actor}${event.action === 'FORWARDED' ? '批准，转总经理' : event.action_display}`,
      comment: event.comment,
      time: formatDateTime(event.created_at)
    }))
);

onMounted(load);
</script>

<template>
  <main class="wage-approval">
    <PageState :loading="loading" :error="loadError" error-title="工价没有打开" @retry="load">
      <template v-if="scheme">
        <header>
          <h1 class="text-18px font-600 leading-28px">{{ scheme.product.name }} · {{ scheme.workshop.name }}</h1>
          <p class="text-secondary">
            {{ scheme.production_task.task_number }}，{{ scheme.created_by }}提交，{{
              scheme.parent_scheme ? '改工价' : '新工价'
            }}
          </p>
          <p v-if="scheme.remark" class="mt-4px">备注：{{ scheme.remark }}</p>
        </header>

        <ul class="lines" aria-label="工价明细">
          <li v-for="line in lines" :key="line.id" data-testid="approval-line">
            <div class="min-w-0 flex-1">
              <strong class="block break-words font-500">{{ line.operation_name }}</strong>
              <span v-if="lineNote(line)" class="block break-words text-13px text-secondary">{{ lineNote(line) }}</span>
            </div>
            <div class="shrink-0 text-right">
              <strong class="block font-600">{{ formatWageMoney(line.declared_price) }}</strong>
              <span class="block text-13px text-secondary">
                <template v-if="(line.times_per_product ?? 1) > 1">
                  {{ plainPrice(line.unit_price) }} × {{ line.times_per_product }} 次，
                </template>
                共 {{ compactDecimal(line.required_quantity) }}
              </span>
            </div>
          </li>
        </ul>

        <dl class="totals">
          <div>
            <dt>{{ unit }}</dt>
            <dd>{{ formatWageMoney(scheme.declared_total) }}</dd>
          </div>
          <div>
            <dt>整单合计</dt>
            <dd>{{ formatWageMoney(scheme.estimated_total) }}</dd>
          </div>
        </dl>

        <ol class="history" aria-label="审批记录">
          <li v-for="event in history" :key="event.id">
            {{ event.time }} {{ event.text }}
            <template v-if="event.comment">：{{ event.comment }}</template>
          </li>
        </ol>
      </template>
    </PageState>

    <footer v-if="scheme && !loadError" class="actions" aria-live="polite">
      <p v-if="actionError" class="w-full text-danger" role="alert">{{ actionError }}</p>
      <template v-if="canDecide">
        <ElButton size="large" :disabled="Boolean(acting)" :loading="acting === 'return'" @click="returnBack">
          退回
        </ElButton>
        <ElButton
          class="flex-1"
          size="large"
          type="primary"
          :disabled="Boolean(acting)"
          :loading="acting === 'approve'"
          @click="approve"
        >
          批准
        </ElButton>
      </template>
      <strong v-else class="font-600" data-testid="approval-result">{{ result }}</strong>
    </footer>
  </main>
</template>

<style scoped lang="scss">
.wage-approval {
  display: flex;
  max-width: 640px;
  min-height: 100%;
  flex-direction: column;
  margin: 0 auto;
  padding: 16px 16px 0;
  color: var(--erp-color-text-primary);
  background: var(--erp-color-surface);
  font-size: 15px;
  line-height: 24px;
}

.lines li {
  display: flex;
  gap: 12px;
  padding: 10px 0;
  border-top: 1px solid var(--erp-color-border);
}

.lines {
  margin-top: 12px;
  border-bottom: 1px solid var(--erp-color-border);
}

.totals {
  margin-top: 10px;

  div {
    display: flex;
    justify-content: space-between;
    font-weight: 600;
  }
}

.history {
  margin: 12px 0 20px;
  color: var(--erp-color-text-secondary);
  font-size: 13px;
  line-height: 22px;
}

// 按钮一直在手指够得着的地方，长单子不用拉到底
.actions {
  position: sticky;
  bottom: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin: auto -16px 0;
  padding: 12px 16px calc(12px + env(safe-area-inset-bottom));
  border-top: 1px solid var(--erp-color-border);
  background: var(--erp-color-surface);

  :deep(.el-button) {
    min-width: 104px;
    margin: 0;
  }
}
</style>
