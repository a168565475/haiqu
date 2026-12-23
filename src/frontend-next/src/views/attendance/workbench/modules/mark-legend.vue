<script setup lang="ts">
/** 月表里颜色和小字的意思 */
defineProps<{ canSeePay: boolean }>();
</script>

<template>
  <p class="flex flex-wrap gap-x-12px px-20px py-6px text-12px text-secondary" aria-label="考勤图例">
    <span>绿底 休息</span>
    <span>黄底 异常待处理</span>
    <span>扣{{ canSeePay ? ' 当日扣款' : '' }}</span>
    <span>支 预支</span>
    <span>补 补卡/处理</span>
    <span>图 凭证</span>
  </p>
</template>
