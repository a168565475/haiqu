<script setup lang="ts">
import {
  nextTick,
  onActivated,
  onBeforeUnmount,
  onDeactivated,
  onMounted,
  provide,
  ref,
  shallowReactive,
  watch
} from 'vue';
import type { VNode } from 'vue';
import { routeLocationKey } from 'vue-router';
import type { RouteLocationNormalizedLoaded } from 'vue-router';
import { pageActiveKey } from '@/composables/usePageActive';

const props = defineProps<{ route: RouteLocationNormalizedLoaded; page?: VNode }>();

// 后台页签保留自己的地址，不跟随当前页签变化
const localRoute = shallowReactive({ ...props.route });
provide(routeLocationKey, localRoute);
watch(
  () => props.route.fullPath,
  () => Object.assign(localRoute, props.route)
);

const active = ref(true);
provide(pageActiveKey, active);

const container = ref<HTMLElement>();
const positions = new Map<Element, { top: number; left: number }>();
let main: HTMLElement | null = null;

function rememberScroll({ target }: Event) {
  if (target instanceof Element) positions.set(target, { top: target.scrollTop, left: target.scrollLeft });
}

async function activate() {
  active.value = true;
  await nextTick();
  if (!active.value || main || !container.value?.isConnected) return;
  main = container.value.closest<HTMLElement>('#erp-main-content');
  if (!main) return;
  main.scrollTo(positions.get(main)?.left ?? 0, positions.get(main)?.top ?? 0);
  positions.forEach((position, element) => {
    if (element === main) return;
    if (container.value?.contains(element)) element.scrollTo(position.left, position.top);
    else positions.delete(element);
  });
  main.addEventListener('scroll', rememberScroll, true);
  main.focus({ preventScroll: true });
}

function deactivate() {
  active.value = false;
  main?.removeEventListener('scroll', rememberScroll, true);
  main = null;
}

onMounted(activate);
onActivated(activate);
onDeactivated(deactivate);
onBeforeUnmount(deactivate);
</script>

<template>
  <div ref="container" class="h-full min-h-0 p-16px" data-page-container>
    <component :is="page" />
  </div>
</template>
