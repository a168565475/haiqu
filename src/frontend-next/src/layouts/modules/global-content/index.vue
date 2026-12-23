<script setup lang="ts">
import { computed } from 'vue';
import type { VNode } from 'vue';
import type { RouteLocationNormalizedLoaded } from 'vue-router';
import { pageInstanceKey } from '@/utils/pageInstanceKey';
import { createPageTab } from '@/utils/pageTabs';
import { useAuthStore } from '@/stores/auth';
import { usePageTabsStore } from '@/stores/pageTabs';
import PageHost from './page-host.vue';

const props = defineProps<{ route: RouteLocationNormalizedLoaded; page?: VNode }>();

const auth = useAuthStore();
const tabs = usePageTabsStore();
const activeId = computed(() => createPageTab(props.route)?.id);
const opened = computed(() => tabs.tabs.some(tab => tab.id === activeId.value));
const instanceKey = computed(() => {
  const { route } = props;
  // 筛选条件写在地址栏的页面，参数变化时继续用同一个页面实例
  const identity = route.meta.queryState ? { ...route, fullPath: route.path } : route;
  return pageInstanceKey(identity, auth.user?.id, auth.identityGeneration);
});
</script>

<template>
  <!-- 每个页签一个缓存；关闭页签时缓存随之释放 -->
  <KeepAlive v-for="tab in tabs.tabs" :key="`${tab.id}:${tab.entryVersion ?? 0}`" :max="1">
    <PageHost v-if="activeId === tab.id" :key="instanceKey" :route="route" :page="page" />
  </KeepAlive>
  <PageHost v-if="!opened" :key="instanceKey" :route="route" :page="page" />
</template>
