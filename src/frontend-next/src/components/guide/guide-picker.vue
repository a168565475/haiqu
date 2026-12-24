<script setup lang="ts">
import { ArrowRight, Search } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PickerItem } from './doc-guide';

/** 引导的第一步：选一张真实的单子，点一下就开始 */
defineProps<{
  title: string;
  question: string;
  searchLabel: string;
  placeholder: string;
  items: PickerItem[];
  loading: boolean;
  error: string;
  empty: string;
  note?: string;
  choiceLabel?: string;
}>();
const emit = defineEmits<{ input: []; load: []; pick: [item: PickerItem, choice: string] }>();
const visible = defineModel<boolean>({ required: true });
const keyword = defineModel<string>('keyword', { required: true });

const only = ({ choices }: PickerItem) => (choices.length === 1 ? choices[0] : undefined);
function pickOnly(item: PickerItem) {
  const choice = only(item);
  if (choice) emit('pick', item, choice.key);
}
</script>

<template>
  <AppWindowDialog v-model="visible" :title="title" :width="680" :height="620" :minimizable="false">
    <div class="h-full flex-col gap-12px" data-testid="guide-task-picker">
      <p class="shrink-0 text-16px font-600">{{ question }}</p>
      <div class="flex shrink-0 flex-wrap gap-12px">
        <ElInput
          v-model="keyword"
          class="w-260px!"
          clearable
          :prefix-icon="Search"
          :aria-label="searchLabel"
          :placeholder="placeholder"
          @input="emit('input')"
          @keydown.enter="emit('load')"
        />
        <slot name="filters" />
      </div>

      <div v-loading="loading" class="min-h-0 flex-1 overflow-auto" :aria-busy="loading">
        <div v-if="error" class="flex-col-center gap-12px p-32px" role="alert">
          <p>{{ error }}</p>
          <ElButton type="primary" @click="emit('load')">重试</ElButton>
        </div>
        <ul v-else-if="items.length" class="flex-col gap-8px">
          <li v-for="item in items" :key="item.key" class="doc-row">
            <component
              :is="only(item) ? 'button' : 'div'"
              class="doc-main"
              :type="only(item) ? 'button' : undefined"
              data-testid="guide-task"
              @click="pickOnly(item)"
            >
              <span class="min-w-0 flex-1">
                <strong class="block text-16px font-600 leading-24px">{{ item.title }}</strong>
                <span class="block text-14px text-secondary leading-22px">{{ item.note }}</span>
              </span>
              <ElIcon v-if="only(item)" :size="18"><ArrowRight /></ElIcon>
              <StatusTag v-else-if="!item.choices.length && item.status" v-bind="item.status" />
            </component>
            <div v-if="item.choices.length > 1" class="flex flex-wrap items-center gap-8px px-14px pb-12px">
              <span>{{ choiceLabel || '做哪一项：' }}</span>
              <ElButton v-for="choice in item.choices" :key="choice.key" @click="emit('pick', item, choice.key)">
                {{ choice.label }}
              </ElButton>
            </div>
          </li>
        </ul>
        <p v-else-if="!loading" class="p-32px text-center text-secondary">{{ empty }}</p>
      </div>
      <p v-if="note && !error" class="shrink-0 text-secondary">{{ note }}</p>
    </div>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.doc-row {
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
}

.doc-main {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  border: 0;
  border-radius: inherit;
  color: var(--erp-color-text-primary);
  background: none;
  font: inherit;
  text-align: left;
}

button.doc-main {
  cursor: pointer;

  &:hover {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-focus);
  }
}
</style>
