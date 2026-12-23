<script setup lang="ts">
import { computed } from 'vue';
import ListSearch from '@/components/list/list-search.vue';
import type { AssistantMeta, AssistantMethod } from '@/types/outreach';

const props = defineProps<{ meta: AssistantMeta | null; methods: AssistantMethod[]; loaded: boolean }>();
const emit = defineEmits<{ open: [id: string] }>();
const group = defineModel<string>('group', { required: true });
const query = defineModel<string>('query', { required: true });

const groups = computed(() => [
  { code: '', name: '全部', count: props.meta?.method_total },
  ...(props.meta?.method_groups ?? [])
]);
</script>

<template>
  <div>
    <nav
      class="min-h-0 overflow-auto border-1 border-line rounded-8px border-solid bg-surface p-12px"
      aria-label="方法分类"
    >
      <button
        v-for="item in groups"
        :key="item.code"
        type="button"
        class="group-button"
        :class="{ 'is-active': item.code === group }"
        :aria-pressed="item.code === group"
        @click="group = item.code"
      >
        {{ item.name }}
        <span class="text-12px text-secondary">{{ item.count }}</span>
      </button>
    </nav>
    <section
      class="min-h-0 min-w-0 flex-col border-1 border-line rounded-8px border-solid bg-surface"
      aria-label="方法"
    >
      <header class="border-b-1 border-line border-solid px-16px py-12px">
        <ListSearch v-model="query" label="搜索方法" class="w-224px!" placeholder="名称、编号" />
      </header>
      <ul class="min-h-0 flex-1 overflow-auto px-8px py-4px">
        <li v-for="row in methods" :key="row.id">
          <button type="button" class="method" @click="emit('open', row.id)">
            <span class="w-88px shrink-0 text-secondary">{{ row.id }}</span>
            <span class="min-w-0 flex-1 ellipsis-text text-primary" :title="row.title">{{ row.title }}</span>
            <span class="w-160px shrink-0 ellipsis-text text-secondary">{{ row.group_name }}</span>
          </button>
        </li>
        <li v-if="loaded && !methods.length" class="py-40px text-center text-secondary">没有匹配的方法</li>
      </ul>
    </section>
  </div>
</template>

<style scoped lang="scss">
.group-button,
.method {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 36px;
  padding: 4px 10px;
  border-radius: 6px;
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }
}

.group-button {
  justify-content: space-between;

  &.is-active {
    background: var(--erp-color-selected);
    color: var(--erp-color-selected-text);
    font-weight: 600;
  }
}
</style>
