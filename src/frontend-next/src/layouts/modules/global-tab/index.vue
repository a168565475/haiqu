<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Close } from '@element-plus/icons-vue';
import { useThemeStore } from '@/store/modules/theme';
import { hasUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { createPageTab } from '@/utils/pageTabs';
import type { PageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';

const route = useRoute();
const router = useRouter();
const store = usePageTabsStore();
const themeStore = useThemeStore();
const list = ref<HTMLElement>();
const activeId = computed(() => createPageTab(route)?.id);

watch(
  [activeId, () => store.tabs.length],
  async () => {
    await nextTick();
    list.value?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
  },
  { immediate: true }
);

async function navigate(action: () => Promise<unknown>) {
  if (store.navigating) return;
  store.navigating = true;
  try {
    await action();
  } catch {
    ElMessage.error('页面切换失败，请重试。');
  } finally {
    store.navigating = false;
  }
}

/** 页签多到一行放不下时，用鼠标滚轮左右翻 */
function scrollTabs(event: WheelEvent) {
  if (list.value && !event.deltaX) list.value.scrollLeft += event.deltaY;
}

function openTab(tab: PageTab) {
  if (activeId.value !== tab.id) navigate(() => router.push(tab.fullPath));
}

/** 关闭后优先留在新前端里已打开的页面，都没有才回工作台；工作台可能会转去别的页面，多占一个页签 */
function nextTab(tab: PageTab) {
  const index = store.tabs.findIndex(item => item.id === tab.id);
  const others = [...store.tabs.slice(0, index).reverse(), ...store.tabs.slice(index + 1)];
  const usable = others.filter(item => !router.resolve(item.fullPath).meta.legacy);
  return usable.find(item => !item.pinned) ?? usable[0] ?? others[0];
}

async function confirmDiscard(tab: PageTab) {
  if (!hasUnsavedChanges(tab.id)) return true;
  try {
    await ElMessageBox.confirm(`“${tab.title}”里的内容还没保存，关闭后会丢失。`, '有未保存的内容', {
      type: 'warning',
      confirmButtonText: '关闭页签',
      cancelButtonText: '继续填写'
    });
    return true;
  } catch {
    return false;
  }
}

async function closeTab(tab: PageTab) {
  if (store.navigating || tab.pinned || !(await confirmDiscard(tab))) return;
  if (activeId.value !== tab.id) {
    store.removeTab(tab.id);
    return;
  }
  const target = router.resolve(nextTab(tab)?.fullPath ?? '/');
  const { accountId } = store;
  await navigate(async () => {
    const failure = await router.push(target);
    // 未保存保护拦住离开时保留页签
    const left = createPageTab(router.currentRoute.value)?.id !== tab.id;
    if (!failure && left && store.accountId === accountId) store.removeTab(tab.id);
  });
}
</script>

<template>
  <nav class="page-tabs" :class="`is-${themeStore.tabMode}`" aria-label="已打开的页面">
    <div ref="list" class="page-tabs__list" role="tablist" aria-label="页面选项卡" @wheel.passive="scrollTabs">
      <div
        v-for="tab in store.tabs"
        :key="tab.id"
        class="page-tab"
        role="tab"
        :aria-selected="activeId === tab.id"
        :aria-label="tab.title"
        :tabindex="activeId === tab.id ? 0 : -1"
        @keydown.enter.self.prevent="openTab(tab)"
        @keydown.space.self.prevent="openTab(tab)"
      >
        <button
          type="button"
          class="page-tab__open"
          :title="tab.title"
          :disabled="store.navigating"
          @click="openTab(tab)"
        >
          {{ tab.title }}
        </button>
        <button
          v-if="!tab.pinned"
          type="button"
          class="page-tab__close"
          :aria-label="`关闭${tab.title}`"
          :disabled="store.navigating"
          @click="closeTab(tab)"
        >
          <ElIcon :size="12"><Close /></ElIcon>
        </button>
      </div>
    </div>
  </nav>
</template>

<style scoped lang="scss">
.page-tabs {
  height: 100%;
  padding: 0 16px;
  background: var(--erp-color-surface);
  box-shadow: 0 1px 2px rgb(0 21 41 / 8%);

  &__list {
    display: flex;
    align-items: flex-end;
    height: 100%;
    overflow: auto hidden;
    scrollbar-width: none;
  }
}

/* 谷歌风格：当前页签的底边向两侧外弯，和内容区连成一体 */
.page-tab {
  --tab-fill: transparent;
  --tab-curve: 10px;

  position: relative;
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
  max-width: 240px;
  height: calc(100% - 8px);
  margin: 0 5px;
  padding: 0 14px;
  border-radius: 10px 10px 0 0;
  color: var(--erp-color-text-secondary);
  background: var(--tab-fill);
  font-size: 14px;

  &::before,
  &::after {
    position: absolute;
    bottom: 0;
    width: var(--tab-curve);
    height: var(--tab-curve);
    content: '';
  }

  &::before {
    right: 100%;
    background: radial-gradient(
      circle at 0 0,
      transparent var(--tab-curve),
      var(--tab-fill) calc(var(--tab-curve) + 0.5px)
    );
  }

  &::after {
    left: 100%;
    background: radial-gradient(
      circle at 100% 0,
      transparent var(--tab-curve),
      var(--tab-fill) calc(var(--tab-curve) + 0.5px)
    );
  }

  &:hover {
    --tab-fill: var(--erp-color-neutral-hover);
  }

  &:focus-visible {
    outline-offset: -3px;
  }

  &[aria-selected='true'] {
    --tab-fill: var(--erp-color-selected);

    z-index: 1;
    color: var(--erp-color-selected-text);
    font-weight: 500;
  }

  button {
    color: inherit;
    background: transparent;
  }

  &__open {
    overflow: hidden;
    line-height: 28px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__close {
    display: grid;
    width: 18px;
    height: 18px;
    flex: none;
    border-radius: 50%;
    place-items: center;

    &:hover {
      color: var(--erp-color-text-inverse);
      background: var(--erp-color-brand);
    }
  }
}

/* 按钮风格：每个页签是一个带边框的小按钮 */
.is-button {
  .page-tabs__list {
    align-items: center;
    gap: 10px;
  }

  .page-tab {
    height: calc(100% - 14px);
    margin: 0;
    border: 1px solid var(--erp-color-border);
    border-radius: var(--erp-radius-control);

    &::before,
    &::after {
      display: none;
    }

    &[aria-selected='true'] {
      border-color: var(--erp-color-brand-light-5);
    }
  }
}
</style>
