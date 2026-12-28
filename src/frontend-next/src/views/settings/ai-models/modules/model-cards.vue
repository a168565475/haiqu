<script setup lang="ts">
import type { AiModelOption } from '@/types/outreach';

/** 选型号的一排卡片，带每百万 tokens 的人民币价 */
const props = defineProps<{ models: AiModelOption[]; exact: boolean; disabled: boolean }>();
const chosen = defineModel<string>({ required: true });

/** OpenAI 是按汇率换过来的，留两位小数；DeepSeek 本来就是人民币价，原样写 */
const price = (value: number) => (props.exact ? Number(value) : Number(value).toFixed(2));
</script>

<template>
  <div class="model-cards" role="radiogroup" aria-label="型号">
    <button
      v-for="item in models"
      :key="item.id"
      type="button"
      role="radio"
      class="model-card"
      :class="{ 'is-on': chosen === item.id }"
      :aria-checked="chosen === item.id"
      :disabled="disabled"
      @click="chosen = item.id"
    >
      <strong class="font-600">{{ item.name }}</strong>
      <span class="flex gap-12px text-12px text-secondary">
        <span>输入 ¥{{ price(item.input_price_cny) }}</span>
        <span>缓存 ¥{{ price(item.cached_price_cny) }}</span>
        <span>输出 ¥{{ price(item.output_price_cny) }}</span>
      </span>
    </button>
  </div>
</template>

<style scoped lang="scss">
.model-cards {
  display: grid;
  width: 100%;
  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 8px;
}

.model-card {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 12px;
  border: 1px solid var(--erp-color-control-border);
  border-radius: var(--erp-radius-control);
  color: inherit;
  background: var(--erp-color-surface);
  font: inherit;
  line-height: 20px;
  text-align: left;
  cursor: pointer;

  &:hover:not(:disabled) {
    border-color: var(--erp-color-brand);
  }

  &.is-on {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-selected);
  }

  &:disabled {
    cursor: default;
  }
}
</style>
