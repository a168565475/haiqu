<script setup lang="ts" generic="Value">
import { computed, onMounted, ref, shallowRef } from 'vue';
import type { Ref } from 'vue';
import { useDebounceFn } from '@vueuse/core';
import { apiErrorMessage } from '@/utils/api-error';
import type { DocGuide, GuideDoc, PickerItem } from './doc-guide';
import GuidePicker from './guide-picker.vue';

/** 列出现在等着办的单子，选一张就开始 */
const props = defineProps<{ guide: DocGuide<Value>; search?: string }>();
const emit = defineEmits<{ pick: [value: Value] }>();
const visible = defineModel<boolean>({ required: true });

const docs = shallowRef([]) as Ref<GuideDoc<Value>[]>;
const keyword = ref(props.search ?? '');
const appliedKeyword = ref('');
const loading = ref(false);
const error = ref('');
let latest = 0;

const empty = computed(() =>
  appliedKeyword.value ? `没有找到含“${appliedKeyword.value}”、现在能办的单子。` : props.guide.empty
);

async function load() {
  latest += 1;
  const request = latest;
  const search = keyword.value.trim();
  loading.value = true;
  error.value = '';
  try {
    const result = await props.guide.load(search);
    if (request !== latest) return;
    appliedKeyword.value = search;
    docs.value = result;
  } catch (cause) {
    if (request === latest) error.value = apiErrorMessage(cause, { fallback: '单子没有读出来，请重试。' });
  } finally {
    if (request === latest) loading.value = false;
  }
}
const loadSoon = useDebounceFn(load, 300);

function pick(item: PickerItem, choiceKey: string) {
  const choice = docs.value.find(doc => doc.key === item.key)?.choices.find(({ key }) => key === choiceKey);
  if (!choice) return;
  visible.value = false;
  emit('pick', choice.value);
}

onMounted(load);
</script>

<template>
  <GuidePicker
    v-model="visible"
    v-model:keyword="keyword"
    :title="guide.title"
    :question="guide.question"
    search-label="找单子"
    :placeholder="guide.placeholder"
    :items="docs"
    :loading="loading"
    :error="error"
    :empty="empty"
    :note="appliedKeyword ? '' : guide.note"
    :choice-label="guide.choiceLabel"
    @input="loadSoon"
    @load="load"
    @pick="pick"
  />
</template>
