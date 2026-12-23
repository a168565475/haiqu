<script setup lang="ts">
import type { StatusTone } from './status-tone';

defineProps<{ tone: StatusTone; label: string }>();
</script>

<template>
  <span class="status-tag" :class="`is-${tone}`">{{ label }}</span>
</template>

<style scoped lang="scss">
.status-tag {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  padding: 1px 8px;
  border: 1px solid;
  border-radius: var(--erp-radius-tag);
  font-size: 12px;
  font-weight: 500;
  line-height: 18px;
  text-overflow: ellipsis;
  vertical-align: middle;
  white-space: nowrap;
}

.is-neutral {
  border-color: var(--erp-status-neutral-border);
  color: var(--erp-status-neutral-text);
  background: var(--erp-status-neutral-background);
}

$tones: (
  waiting: warning,
  active: info,
  done: success,
  danger: danger
);

@each $tone, $color in $tones {
  .is-#{$tone} {
    border-color: var(--erp-color-#{$color}-border);
    color: var(--erp-color-#{$color});
    background: var(--erp-color-#{$color}-soft);
  }
}
</style>
