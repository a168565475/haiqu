<script setup lang="ts">
import { Check } from '@element-plus/icons-vue';

/** 横向步骤条：current 是当前步骤的序号，stopped 表示停在这一步（暂停、取消） */
withDefaults(defineProps<{ label: string; steps: string[]; current: number; stopped?: boolean }>(), {
  stopped: false
});
</script>

<template>
  <ol class="steps" :aria-label="label">
    <li
      v-for="(step, index) in steps"
      :key="step"
      :class="{
        'is-done': index < current,
        'is-current': index === current,
        'is-stopped': stopped && index === current
      }"
      :aria-current="index === current ? 'step' : undefined"
    >
      <i aria-hidden="true">
        <ElIcon v-if="index < current"><Check /></ElIcon>
        <template v-else>{{ index + 1 }}</template>
      </i>
      <span>{{ step }}</span>
    </li>
  </ol>
</template>

<style scoped lang="scss">
.steps {
  display: flex;
  gap: 12px;

  li {
    display: flex;
    flex: 1;
    align-items: center;
    gap: 8px;
    color: var(--erp-color-text-secondary);
    white-space: nowrap;

    // 步骤之间的连线
    &:not(:last-child)::after {
      flex: 1;
      height: 1px;
      margin-left: 4px;
      background: var(--erp-color-border);
      content: '';
    }

    &:last-child {
      flex: none;
    }
  }

  i {
    display: grid;
    width: 22px;
    height: 22px;
    flex: none;
    border: 1px solid var(--erp-color-control-border);
    border-radius: 50%;
    font-size: 12px;
    font-style: normal;
    place-items: center;
  }

  .is-done {
    color: var(--erp-color-text-primary);

    i {
      border-color: var(--erp-color-info-border);
      color: var(--erp-color-info);
      background: var(--erp-color-info-soft);
    }

    &::after {
      background: var(--erp-color-info-border);
    }
  }

  .is-current {
    color: var(--erp-color-text-primary);
    font-weight: 600;

    i {
      border-color: var(--erp-color-brand);
      color: #fff;
      background: var(--erp-color-brand);
    }
  }

  .is-stopped i {
    border-color: var(--erp-color-warning-border);
    color: var(--erp-color-warning);
    background: var(--erp-color-warning-soft);
  }
}
</style>
