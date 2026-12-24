<script setup lang="ts">
/** 按金额或数量从高到低的对比列表 */
export interface RankItem {
  key: string;
  name: string;
  note?: string;
  value: string;
  /** 相对第一名的比例，0～100 */
  percent: number;
}

defineProps<{ items: RankItem[]; clickable?: boolean; tone?: 'danger' }>();
const emit = defineEmits<{ select: [key: string] }>();
</script>

<template>
  <div class="ranks" :class="tone && `is-${tone}`">
    <component
      :is="clickable ? 'button' : 'div'"
      v-for="item in items"
      :key="item.key"
      class="rank"
      :type="clickable ? 'button' : undefined"
      @click="clickable && emit('select', item.key)"
    >
      <span class="flex items-baseline gap-8px">
        <strong class="min-w-0 break-words font-500">{{ item.name }}</strong>
        <small v-if="item.note" class="text-12px text-secondary">{{ item.note }}</small>
        <b class="ml-auto shrink-0 font-600">{{ item.value }}</b>
      </span>
      <span class="track" aria-hidden="true"><i :style="{ width: `${item.percent}%` }"></i></span>
    </component>
  </div>
</template>

<style scoped lang="scss">
.ranks {
  display: grid;
  gap: 4px;
}

.rank {
  display: grid;
  width: 100%;
  gap: 5px;
  padding: 6px 0;
  color: inherit;
  background: transparent;
  text-align: left;
}

button.rank {
  cursor: pointer;

  &:hover strong {
    color: var(--erp-color-selected-text);
    text-decoration: underline;
  }
}

.track {
  display: block;
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--erp-color-neutral-hover);

  i {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: var(--erp-color-brand);
  }
}

.is-danger .track i {
  background: var(--erp-color-danger);
}
</style>
