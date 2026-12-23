<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { getRoleCard } from '@/api/wecomWorkbench';
import { useWorkbenchCardCache } from '@/composables/useWorkbenchCardCache';
import { isWeComBrowser } from '@/utils/wecom';
import { useAuthStore } from '@/stores/auth';
import { roleCards, wecomCardHref } from '@/views/workbench/wecomCardRoles';
import type { CardKind } from '@/views/workbench/wecomCardRoles';
import WecomCard from '../../components/wecom-card.vue';
import { directorWorkshop } from '../director-workshop';

const props = defineProps<{ kind: CardKind }>();
const auth = useAuthStore();
const router = useRouter();
const card = computed(() => roleCards[props.kind]);
const { snapshot, savedAt, refreshing, error, retry } = useWorkbenchCardCache(
  () => props.kind,
  signal => getRoleCard(props.kind, signal, directorWorkshop(auth.user))
);

/** 没有权限的指标不显示 */
const visibleMetrics = computed(() =>
  card.value.metrics.flatMap(([key, label], index) => {
    const count = snapshot.value?.counts[index];
    return count === null || count === undefined ? [] : [{ key, label, count }];
  })
);

function recordLink(metric: string) {
  return wecomCardHref(router.resolve({ name: 'role-workbench-webview', params: { metric } }).href, isWeComBrowser());
}
</script>

<template>
  <WecomCard class="role-card" :title="card.title" :saved-at="savedAt">
    <div v-if="visibleMetrics.length" class="metrics">
      <a v-for="{ key, label, count } in visibleMetrics" :key="key" :href="recordLink(key)">
        <strong>{{ count }}</strong>
        <span>{{ label }}</span>
      </a>
    </div>
    <p v-else-if="snapshot" class="my-auto text-secondary">当前账号暂无可查看的岗位待办。</p>
    <p v-if="error" class="text-13px" role="alert">
      {{ error }}
      <ElButton link type="primary" @click="retry">重试</ElButton>
    </p>
    <p v-else-if="!snapshot || refreshing" class="text-13px text-secondary" role="status">
      {{ snapshot ? '正在更新…' : '正在读取待办…' }}
    </p>
  </WecomCard>
</template>
