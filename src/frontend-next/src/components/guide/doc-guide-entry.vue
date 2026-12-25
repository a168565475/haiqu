<script setup lang="ts" generic="Value">
import { computed, defineAsyncComponent, ref, shallowRef } from 'vue';
import { ArrowDown, Guide } from '@element-plus/icons-vue';
import type { DocGuide } from './doc-guide';
import { onGuideRequest } from './guide-request';

/** “教我……”入口：只有一种就是按钮，有几种就点开选；选好单子后交给页面打开 */
const props = defineProps<{ guides: DocGuide<Value>[]; disabled?: boolean }>();
const emit = defineEmits<{ pick: [value: Value, guide: string] }>();
/** 点了才加载 */
const DocPicker = defineAsyncComponent(() => import('./doc-picker.vue'));

const current = shallowRef<DocGuide<Value>>();
const visible = computed({
  get: () => Boolean(current.value),
  set: shown => {
    if (!shown) current.value = undefined;
  }
});
const single = computed(() => (props.guides.length === 1 ? props.guides[0] : undefined));

/** 选好时窗口先关，关掉前记住是哪一种 */
let picked = '';
const keyword = ref('');
/** 窗口开着时又要求一次，要重新打开，按新的单号找 */
const opened = ref(0);

function start(key: string, search = '') {
  picked = key;
  keyword.value = search;
  opened.value += 1;
  current.value = props.guides.find(guide => guide.key === key);
}
onGuideRequest(() => (props.disabled ? [] : props.guides.map(guide => guide.key)), start);
function pick(value: unknown) {
  emit('pick', value as Value, picked);
}
defineExpose({ start });
</script>

<template>
  <ElButton v-if="single" :icon="Guide" :disabled="disabled" @click="start(single.key)">{{ single.title }}</ElButton>
  <ElDropdown v-else-if="guides.length" trigger="click" :disabled="disabled" @command="start($event)">
    <ElButton :icon="Guide" :disabled="disabled">
      教我操作
      <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
    </ElButton>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem v-for="guide in guides" :key="guide.key" :command="guide.key">{{ guide.title }}</ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
  <DocPicker v-if="current" :key="opened" v-model="visible" :guide="current" :search="keyword" @pick="pick" />
</template>
