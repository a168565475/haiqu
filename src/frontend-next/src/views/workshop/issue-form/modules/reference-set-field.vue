<script setup lang="ts">
import { computed } from 'vue';
import { validSetCount } from '@/utils/materialIssueQuantities';

/** 按订单套数推算申请数量的输入框 */
const props = defineProps<{ inputId: string; label: string; fieldName: string; modelValue: string; unit?: string }>();
const emit = defineEmits<{ 'update:modelValue': [value: string] }>();
const invalid = computed(() => Boolean(props.modelValue) && !validSetCount(props.modelValue));
</script>

<template>
  <div class="reference-set-field flex-y-center gap-6px whitespace-nowrap">
    <label :for="inputId">{{ label }}</label>
    <ElInput
      :id="inputId"
      class="w-104px!"
      :model-value="modelValue"
      :aria-label="fieldName"
      inputmode="numeric"
      @update:model-value="emit('update:modelValue', $event)"
    />
    <span v-if="unit">{{ unit }}</span>
    <span v-if="invalid" role="alert" class="text-danger">请输入 1 至 2147483647 的整数</span>
  </div>
</template>
