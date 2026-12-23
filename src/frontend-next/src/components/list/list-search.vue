<script setup lang="ts">
import { Search } from '@element-plus/icons-vue';

defineProps<{ label: string; placeholder: string }>();
const emit = defineEmits<{ search: [] }>();
const keyword = defineModel<string>({ required: true });

function handleEnter(event: Event | KeyboardEvent) {
  // 输入法选词时的回车不触发查询，也不能提交外层表单；Safari 选词结束时只能靠 229 判断
  event.preventDefault();
  const { isComposing, keyCode } = event as KeyboardEvent;
  if (!isComposing && keyCode !== 229) emit('search');
}
</script>

<template>
  <ElInput
    v-model="keyword"
    class="list-search"
    :aria-label="label"
    :placeholder="placeholder"
    :prefix-icon="Search"
    clearable
    @keydown.enter="handleEnter"
    @clear="emit('search')"
  />
</template>
