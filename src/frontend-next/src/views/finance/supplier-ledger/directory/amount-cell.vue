<script setup lang="ts">
import type { DirectoryAmount } from '@/types/financeLedgerDirectory';
import { money } from './directory-amounts';

/** 目录里的金额：有数的点开看逐笔，原表空白的显示横线 */
defineProps<{ value: DirectoryAmount | undefined; title?: string }>();
const emit = defineEmits<{ open: [] }>();
</script>

<template>
  <button v-if="value !== null && value !== undefined" type="button" :title="title" @click="emit('open')">
    {{ money(value) }}
  </button>
  <span v-else>—</span>
</template>
