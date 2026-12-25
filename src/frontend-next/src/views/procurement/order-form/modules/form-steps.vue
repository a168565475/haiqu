<script setup lang="ts">
import { Check } from '@element-plus/icons-vue';

/** 采购填写的两步，填完在弹窗里核对并确认 */
defineProps<{ current: number }>();
const steps = ['选择打样单', '填写并确认'];
</script>

<template>
  <ol class="form-steps" aria-label="采购步骤">
    <li
      v-for="(step, index) in steps"
      :key="step"
      :class="{ 'is-done': index < current, 'is-current': index === current }"
      :aria-current="index === current ? 'step' : undefined"
    >
      <i aria-hidden="true">
        <ElIcon v-if="index < current"><Check /></ElIcon>
        <template v-else>{{ index + 1 }}</template>
      </i>
      {{ step }}
    </li>
  </ol>
</template>

<style scoped lang="scss">
.form-steps {
  display: flex;
  align-items: center;
  color: var(--erp-color-text-secondary);

  li {
    display: flex;
    align-items: center;
    gap: 6px;
    white-space: nowrap;

    &:not(:last-child)::after {
      width: 20px;
      height: 1px;
      margin: 0 8px 0 2px;
      background: var(--erp-color-control-border);
      content: '';
    }
  }

  i {
    display: grid;
    width: 20px;
    height: 20px;
    border: 1px solid var(--erp-color-control-border);
    border-radius: 50%;
    font-size: 12px;
    font-style: normal;
    place-items: center;
  }

  .is-done i {
    border-color: var(--erp-color-info-border);
    color: var(--erp-color-info);
    background: var(--erp-color-info-soft);
  }

  .is-current {
    color: var(--erp-color-text-primary);
    font-weight: 600;

    i {
      border-color: var(--erp-color-brand);
      color: var(--erp-color-text-inverse);
      background: var(--erp-color-brand);
    }
  }
}
</style>
