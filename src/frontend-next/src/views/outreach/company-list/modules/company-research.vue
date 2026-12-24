<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type { ResearchCard } from '@/types/outreach';
import { useLeadPermissions } from '../use-lead-permissions';
import { emptyRisks, useResearchCard } from '../use-research-card';
import FinderExtra from './finder-extra.vue';
import ResearchRefs from './research-refs.vue';

const props = defineProps<{ companyId: string }>();
const router = useRouter();
const { canChange, canAssist } = useLeadPermissions();
const { page, card, running, loading, busy, failure, start } = useResearchCard(props.companyId);

const verdictTones: Record<ResearchCard['verdict'], StatusTone> = {
  GOOD: 'done',
  TRY: 'active',
  HOLD: 'danger',
  UNKNOWN: 'neutral'
};
const answers = {
  yes: { mark: '✓', label: '是', color: 'text-success' },
  no: { mark: '✕', label: '否', color: 'text-danger' },
  unknown: { mark: '?', label: '不知道', color: 'text-secondary' }
} as const;
const severities: Record<string, { label: string; tone: StatusTone }> = {
  HIGH: { label: '高', tone: 'danger' },
  MEDIUM: { label: '中', tone: 'waiting' },
  LOW: { label: '低', tone: 'neutral' }
};

const risks = computed(() => card.value?.findings.filter(item => item.kind === 'RISK') ?? []);
const material = computed(() => page.value?.material ?? []);
const materialCount = computed(() => {
  const counts = new Map<string, number>();
  material.value.forEach(item => counts.set(item.label, (counts.get(item.label) ?? 0) + 1));
  if (page.value?.extra?.customs) counts.set('海关', 1);
  if (page.value?.extra?.exhibitions.length) counts.set('展会', page.value.extra.exhibitions.length);
  return [...counts].map(([label, count]) => `${label} ${count}`).join(' · ');
});
const materialOpen = ref<string[]>([]);

/** 谁查的：业务员的名字；系统自动查的写“自动” */
const madeBy = computed(() => (card.value?.auto ? '自动' : card.value?.requested_by_name));

const askAi = () =>
  router.push({ name: 'outreach-assistant', query: { scenario: 'research', company: props.companyId } });
</script>

<template>
  <section v-loading="loading" aria-label="背调">
    <div class="mb-8px flex flex-wrap items-center gap-8px">
      <h3 class="text-15px font-600">背调</h3>
      <span v-if="card" class="text-12px text-secondary">
        {{ formatDateTime(card.finished_at) }}{{ madeBy ? ` · ${madeBy}` : '' }}
      </span>
      <span v-if="page?.auto_waiting" class="text-12px text-secondary">已排自动背调</span>
      <div class="ml-auto flex gap-8px">
        <ElButton v-if="canAssist" @click="askAi">接着问 AI</ElButton>
        <ElButton
          v-if="canChange && page"
          type="primary"
          plain
          :loading="busy || Boolean(running)"
          :disabled="Boolean(page.blocked_reason)"
          :title="page.blocked_reason"
          @click="start"
        >
          {{ running || (card ? '重新背调' : '开始背调') }}
        </ElButton>
      </div>
    </div>

    <p v-if="failure || page?.error" class="mb-8px text-danger">{{ failure || page?.error }}</p>

    <div v-if="card" class="card">
      <p class="flex items-start gap-8px">
        <StatusTag :tone="verdictTones[card.verdict]" :label="card.verdict_label" />
        <strong class="min-w-0 flex-1 font-600">{{ card.reason_zh }}</strong>
      </p>
      <ul class="flex-col gap-4px">
        <li v-for="item in card.checks" :key="item.key" class="row">
          <span class="label">
            <span :class="answers[item.answer].color" :aria-label="answers[item.answer].label" role="img">
              {{ answers[item.answer].mark }}
            </span>
            {{ item.label }}
          </span>
          <span class="content">
            {{ item.why_zh || '—' }}
            <ResearchRefs :ids="item.ids" :refs="card.refs" />
          </span>
        </li>
      </ul>
      <dl class="flex-col gap-6px">
        <div v-if="card.watch_zh" class="row">
          <dt class="label">先知道</dt>
          <dd class="content font-600">{{ card.watch_zh }}</dd>
        </div>
        <div class="row">
          <dt class="label">风险</dt>
          <dd class="content flex-col gap-4px">
            <span v-if="!risks.length" class="text-secondary">{{ emptyRisks(card) }}</span>
            <span v-for="item in risks" :key="item.id">
              <StatusTag
                :tone="severities[item.severity || 'LOW'].tone"
                :label="severities[item.severity || 'LOW'].label"
              />
              <StatusTag v-if="!item.same_company" class="ml-4px" tone="waiting" label="可能是同名公司" />
              {{ item.text }}
              <a class="ml-4px text-12px text-primary" :href="item.url" target="_blank" rel="noopener noreferrer">
                网页
              </a>
            </span>
          </dd>
        </div>
        <div v-if="card.timing.length" class="row">
          <dt class="label">时机</dt>
          <dd class="content flex-col gap-4px">
            <span v-for="item in card.timing" :key="item.text_zh">
              {{ item.text_zh }}
              <ResearchRefs :ids="item.ids" :refs="card.refs" />
            </span>
          </dd>
        </div>
        <div v-if="card.topics.length" class="row">
          <dt class="label">切入话题</dt>
          <dd class="content">
            <ol class="flex-col gap-4px">
              <li v-for="(item, index) in card.topics" :key="item.fact_zh">
                {{ index + 1 }}. {{ item.fact_zh }}
                <ResearchRefs :ids="item.ids" :refs="card.refs" />
                <span v-if="item.offer_zh" class="block pl-16px text-secondary">{{ item.offer_zh }}</span>
              </li>
            </ol>
          </dd>
        </div>
        <div v-if="card.products.length" class="row">
          <dt class="label">主推</dt>
          <dd class="content">{{ card.products.join('、') }}</dd>
        </div>
        <div v-if="card.next_steps.length" class="row">
          <dt class="label">下一步</dt>
          <dd class="content">{{ card.next_steps.join('；') }}</dd>
        </div>
      </dl>
    </div>

    <ElCollapse v-if="materialCount" v-model="materialOpen" class="mt-8px">
      <ElCollapseItem name="material" :title="`查到的资料：${materialCount}`">
        <ul v-if="material.length" class="flex-col gap-4px">
          <li v-for="(item, index) in material" :key="index" class="row">
            <span class="label text-secondary">{{ item.label }}</span>
            <span class="content">
              {{ item.text }}
              <a
                v-if="item.url"
                class="ml-4px text-12px text-primary"
                :href="item.url"
                target="_blank"
                rel="noopener noreferrer"
              >
                网页
              </a>
            </span>
          </li>
        </ul>
        <FinderExtra v-if="page?.extra" class="mt-12px" :extra="page.extra" />
      </ElCollapseItem>
    </ElCollapse>
    <p v-else-if="page && !card && !running" class="text-secondary">还没有背调资料</p>
  </section>
</template>

<style scoped lang="scss">
.card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: 8px;
}

.row {
  display: flex;
  gap: 12px;
}

.label {
  width: 104px;
  flex: none;
}

dt.label {
  color: var(--erp-color-text-secondary);
}

.content {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
}
</style>
