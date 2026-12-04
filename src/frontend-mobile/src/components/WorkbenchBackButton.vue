<script setup lang="ts">
import { useRouter } from 'vue-router'
import { Icon as VanIcon } from 'vant'
import 'vant/es/icon/style'

const props = withDefaults(defineProps<{ to?: string; label?: string; disabled?: boolean }>(), {
  to: '/',
  label: '工作台',
  disabled: false,
})
const router = useRouter()

function goBack() {
  if (props.disabled) return
  if (router) void router.push(props.to)
  else window.location.assign(`/m${props.to === '/' ? '/' : props.to}`)
}
</script>

<template>
  <button
    type="button"
    class="workbench-back"
    :aria-label="`返回${label}`"
    :disabled="disabled"
    @click="goBack"
  >
    <VanIcon name="arrow-left" size="18" aria-hidden="true" />
    <span>{{ label }}</span>
  </button>
</template>

<style scoped>
.workbench-back {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  min-height: 40px;
  padding: 0 10px 0 6px;
  border: 1px solid var(--mobile-border);
  border-radius: 999px;
  background: var(--mobile-canvas);
  color: var(--mobile-text);
  font-size: 14px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
}
.workbench-back:active {
  background: var(--mobile-primary-soft);
  border-color: var(--mobile-primary);
  color: var(--mobile-primary);
}
.workbench-back:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
