<script setup lang="ts">
import { computed } from 'vue';
import type { AmountNote } from '../payroll-amounts';

/** 一个可改的金额；有计算说明时停在上面就能看 */
const props = defineProps<{
  value: number;
  label: string;
  step: number;
  min?: number;
  disabled: boolean;
  note: AmountNote | null;
}>();
const emit = defineEmits<{ change: [value: number] }>();
defineSlots<{ default?: () => unknown }>();

const inputProps = computed(() => ({
  modelValue: props.value,
  ariaLabel: props.label,
  controls: false,
  min: props.min,
  step: props.step,
  precision: 2,
  disabled: props.disabled
}));
</script>

<template>
  <td>
    <ElPopover v-if="note" trigger="hover" placement="top" :width="300">
      <template #reference>
        <div><ElInputNumber v-bind="inputProps" @change="emit('change', $event as number)" /></div>
      </template>
      <strong class="font-600">{{ note.title }}</strong>
      <p v-for="line in note.lines" :key="line">{{ line }}</p>
    </ElPopover>
    <ElInputNumber v-else v-bind="inputProps" @change="emit('change', $event as number)" />
    <slot />
  </td>
</template>
