<script setup lang="ts" generic="Row">
import { computed, ref } from 'vue';
import { formatQuantity } from '@/utils/format';

const props = defineProps<{ title: string; rows: Row[]; empty: string }>();
defineSlots<{ default: (props: { visible: Row[] }) => unknown }>();

const INITIAL = 10;
const expanded = ref(false);
const visible = computed(() => (expanded.value ? props.rows : props.rows.slice(0, INITIAL)));
</script>

<template>
  <section class="overview-list" :aria-label="title">
    <header>
      <h3>{{ title }}</h3>
      <button v-if="rows.length > INITIAL" type="button" :aria-expanded="expanded" @click="expanded = !expanded">
        {{ expanded ? '收起' : `看全部（${formatQuantity(rows.length)}）` }}
      </button>
    </header>
    <slot v-if="rows.length" :visible="visible" />
    <p v-else class="py-16px text-center text-secondary">{{ empty }}</p>
  </section>
</template>

<style scoped>
.overview-list {
  min-width: 0;
}

header {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

h3 {
  font-size: 15px;
  font-weight: 600;
}

button {
  height: 32px;
  color: var(--erp-color-selected-text);
}

button:hover {
  text-decoration: underline;
}
</style>
