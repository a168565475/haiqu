<script setup lang="ts" generic="Key extends string">
const props = defineProps<{ items: Record<Key, string>; label: string }>()
const active = defineModel<Key>({ required: true })

/** 左右键只移动焦点，回车或空格才切换（DESIGN.md 10.18）。 */
function moveFocus(event: KeyboardEvent, step: 1 | -1) {
  const tabs = [...(event.currentTarget as HTMLElement).querySelectorAll<HTMLElement>('[role="tab"]')]
  const current = tabs.indexOf(event.target as HTMLElement)
  tabs[(current + step + tabs.length) % tabs.length]?.focus()
}
</script>

<template>
  <nav class="underline-tabs" role="tablist" :aria-label="props.label"
    @keydown.left.prevent="moveFocus($event, -1)" @keydown.right.prevent="moveFocus($event, 1)">
    <button v-for="(text, key) in props.items" :key="key" type="button" role="tab" :class="{ active: active === key }"
      :aria-selected="active === key" :tabindex="active === key ? 0 : -1" @click="active = key as Key">{{ text }}</button>
  </nav>
</template>

<style scoped>
.underline-tabs { display: flex; flex-wrap: wrap; gap: 6px; }
.underline-tabs button {
  position: relative; height: 32px; padding: 0 12px; border: 0; border-radius: var(--erp-radius-control);
  background: transparent; color: var(--erp-color-text-secondary); cursor: pointer;
  font: 500 13px/20px var(--erp-font-body); white-space: nowrap;
}
.underline-tabs button:hover { background: var(--erp-color-hover); color: var(--erp-color-brand); }
.underline-tabs button.active { color: var(--erp-color-brand); font-weight: 600; }
.underline-tabs button.active::after {
  content: ''; position: absolute; right: 12px; bottom: 0; left: 12px; height: 3px;
  border-radius: 4px 4px 1px 1px; background: var(--erp-tab-active-indicator);
}
.underline-tabs button:focus-visible { outline: 2px solid var(--erp-color-focus); outline-offset: 2px; }
</style>
