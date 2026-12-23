<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import LedgerDirectory from './directory/ledger-directory.vue';
import MonthlyLedger from './modules/monthly-ledger.vue';

/** 供应商往来：默认是 ERP 月度往来；view=directory 或带原表单位编号时看旧账目录 */
const route = useRoute();
const directoryView = computed(() => route.query.view === 'directory' || Boolean(route.query.a_code));
</script>

<template>
  <LedgerDirectory v-if="directoryView" />
  <MonthlyLedger v-else />
</template>
