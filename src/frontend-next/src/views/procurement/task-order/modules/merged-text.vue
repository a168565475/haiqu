<script setup lang="ts">
import RightBrace from '@/components/common/RightBrace.vue';

/** 几行共用一样内容时的文字格。合并的格子够高，放不下可以换行 */
defineProps<{ text: string; merged: boolean; brace: boolean; fan: boolean }>();
</script>

<template>
  <RightBrace v-if="brace" />
  <span class="text" :class="{ 'is-merged': merged, 'pl-10px': brace, 'pr-10px': fan }" :title="text">{{ text }}</span>
  <RightBrace v-if="fan" reverse />
</template>

<style scoped lang="scss">
// 只占一行的格子最多折成两行，行高不变
.text {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-height: 17px;

  &.is-merged {
    display: block;
    line-height: 20px;
  }
}
</style>
