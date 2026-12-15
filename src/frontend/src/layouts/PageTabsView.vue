<script setup lang="ts">
import { computed, type VNode } from 'vue'
import type { RouteLocationNormalizedLoaded } from 'vue-router'
import PageContainer from './PageContainer.vue'
import { usePageTabsStore } from '@/stores/pageTabs'

defineOptions({ inheritAttrs: false })
const props = defineProps<{
  route: RouteLocationNormalizedLoaded
  component?: VNode
  instanceKey: string
}>()
const tabs = usePageTabsStore()
const activeId = computed(() => tabs.tabs.find(tab => tab.fullPath === props.route.fullPath)?.id)
</script>

<template>
  <!-- 路由和组件一起传入，避免后台插槽跟着当前页面重渲染。关闭标签同时释放对应实例。 -->
  <KeepAlive v-for="tab in tabs.tabs" :key="`${tab.id}:${tab.entryVersion ?? 0}`" :max="1">
    <PageContainer v-if="activeId === tab.id" :key="instanceKey" :route="route" :component="component" v-bind="$attrs" />
  </KeepAlive>
  <PageContainer v-if="!activeId" :key="instanceKey" :route="route" :component="component" v-bind="$attrs" />
</template>
