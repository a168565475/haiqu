<script setup lang="ts">
import { nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, provide, ref, shallowReactive, watch, type VNode } from 'vue'
import { routeLocationKey, type RouteLocationNormalizedLoaded } from 'vue-router'
import { pageActiveKey } from '@/composables/usePageActive'

const props = withDefaults(
  defineProps<{
    route: RouteLocationNormalizedLoaded
    component?: VNode
    width?: 'fluid' | 'contained'
    flush?: boolean
    fitViewport?: boolean
  }>(),
  {
    width: 'fluid',
    flush: false,
    fitViewport: false,
  },
)

// 后台页面仍有自己的筛选和单据监听，不能跟随其他标签的路由变化。
const localRoute = shallowReactive({ ...props.route })
provide(routeLocationKey, localRoute)
watch(() => props.route.fullPath, () => Object.assign(localRoute, props.route))

const active = ref(true)
provide(pageActiveKey, active)
const container = ref<HTMLElement>()
const positions = new Map<Element, { top: number; left: number }>()
let main: HTMLElement | null = null

function rememberScroll(event: Event) {
  const el = event.target
  if (!(el instanceof Element)) return
  if (el.scrollTop || el.scrollLeft) positions.set(el, { top: el.scrollTop, left: el.scrollLeft })
  else positions.delete(el)
}

async function activate() {
  active.value = true
  await nextTick()
  if (!active.value || main || !container.value?.isConnected) return
  main = container.value.closest('#erp-main-content')
  if (!main) return
  // 外层工作区由所有标签共用，表格等内部滚动区随各自页面移入移出。
  main.scrollTop = positions.get(main)?.top ?? 0
  main.scrollLeft = positions.get(main)?.left ?? 0
  for (const [el, position] of positions) {
    if (el === main) continue
    if (!container.value.contains(el)) { positions.delete(el); continue }
    el.scrollTop = position.top
    el.scrollLeft = position.left
  }
  main.addEventListener('scroll', rememberScroll, true)
  main.focus({ preventScroll: true })
}
function deactivate() {
  active.value = false
  main?.removeEventListener('scroll', rememberScroll, true)
  main = null
}
onMounted(activate)
onActivated(activate)
onDeactivated(deactivate)
onBeforeUnmount(deactivate)
</script>

<template>
  <div
    ref="container"
    class="page-container"
    :class="[`page-container--${width}`, { 'page-container--flush': flush, 'page-container--fit-viewport': fitViewport }]"
    data-page-container
  >
    <div class="page-container__content">
      <component :is="component" />
    </div>
  </div>
</template>

<style lang="scss" scoped>
.page-container {
  width: 100%;
  min-height: 100%;
  /* 页面外缘由 ErpLayout 统一留白，正文容器不再叠加内边距。 */
  padding: 0;
  background: transparent;
}

.page-container--flush {
  padding: 0;
}

.page-container--fit-viewport {
  display: flex;
  height: 100%;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
}

.page-container--fit-viewport .page-container__content {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}

.page-container--fit-viewport .page-container__content > :deep(*) {
  min-height: 0;
  flex: 1;
}

.page-container__content > :deep(*) {
  padding: 0 !important;
}

.page-container__content :deep(h1) {
  font-size: 34px !important;
  line-height: 44px !important;
}

.page-container--contained .page-container__content {
  width: min(1320px, 100%);
  margin-right: auto;
  margin-left: auto;
}

@media (max-width: 768px) {
  .page-container {
    padding: 0;
  }
}

@media print {
  .page-container {
    padding: 0;
  }
}
</style>
