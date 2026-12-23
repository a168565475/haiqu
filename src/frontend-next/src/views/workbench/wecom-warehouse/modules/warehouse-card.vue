<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { useWorkbenchCardCache } from '@/composables/useWorkbenchCardCache';
import { isWeComBrowser } from '@/utils/wecom';
import type { WarehouseQueue, WarehouseReference } from '@/types/warehouseWorkbench';
import { wecomCardHref } from '@/views/workbench/wecomCardRoles';
import WecomCard from '../../components/wecom-card.vue';
import { cardQueues, loadWarehouseCard } from '../load-card';

const router = useRouter();
const inWeCom = isWeComBrowser();
const { snapshot, savedAt, refreshing, error, retry } = useWorkbenchCardCache(() => 'warehouse', loadWarehouseCard);
const priority = computed(() => snapshot.value?.priority);

function entryUrl(queue: WarehouseQueue, document?: WarehouseReference) {
  const { href } = router.resolve({
    name: 'warehouse-webview',
    params: { queue },
    query: document ? { kind: document.kind, id: document.id } : {}
  });
  return wecomCardHref(href, inWeCom);
}

const metrics = computed(() =>
  cardQueues.map(({ key, label, unit }, index) => {
    const count = snapshot.value?.counts[index] ?? null;
    return {
      key,
      label,
      count,
      href: count === null ? undefined : entryUrl(key),
      description: `${label}，${count === null ? '无查看权限' : `${count} ${unit}`}`
    };
  })
);
</script>

<template>
  <WecomCard class="warehouse-webview-card" title="仓库待办" :saved-at="savedAt">
    <p v-if="!snapshot && error" class="my-auto" role="alert">
      {{ error }}
      <ElButton link type="primary" @click="retry">重试</ElButton>
    </p>
    <p v-else-if="!snapshot" class="my-auto text-secondary" role="status">正在加载仓库待办…</p>
    <template v-else>
      <div class="metrics">
        <a
          v-for="item in metrics"
          :key="item.key"
          :data-queue="item.key"
          :href="item.href"
          :aria-disabled="item.count === null"
          :aria-label="item.description"
        >
          <strong>{{ item.count ?? '—' }}</strong>
          <span>{{ item.label }}</span>
          <small v-if="item.count === null" class="text-12px text-secondary">无查看权限</small>
        </a>
      </div>
      <p v-if="error" class="no-priority text-13px" role="alert">
        {{ error }}
        <ElButton link type="primary" @click="retry">重试</ElButton>
      </p>
      <a v-else-if="priority" class="priority" :href="entryUrl(priority.queue, priority)">
        <b class="shrink-0 text-12px text-warning font-600">先处理</b>
        <span class="min-w-0 flex-1">
          <strong class="block truncate text-13px font-600 leading-18px">{{ priority.title }}</strong>
          <small class="block truncate text-12px text-secondary leading-18px">
            {{ priority.number }}
            <template v-if="priority.detailFailed">· 明细需重试</template>
          </small>
        </span>
        <i aria-hidden="true" class="text-secondary not-italic">›</i>
      </a>
      <p v-else class="no-priority text-13px text-secondary">
        {{ refreshing ? '正在更新…' : '暂无需要优先跟进的到期单据' }}
      </p>
    </template>
  </WecomCard>
</template>

<style scoped>
.priority {
  display: flex;
  min-height: 44px;
  align-items: center;
  gap: 10px;
  padding: 0 10px;
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-neutral-hover);
}
</style>
