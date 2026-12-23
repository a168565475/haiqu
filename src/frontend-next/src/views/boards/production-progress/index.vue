<script setup lang="ts">
import { Odometer } from '@element-plus/icons-vue';
import BoardOrders from '../modules/board-orders.vue';
import BoardPanel from '../modules/board-panel.vue';
import BoardShell from '../modules/board-shell.vue';
import { useProductionBoard } from '../use-production-board';

const { status, orders, scope, notices } = useProductionBoard();
</script>

<template>
  <BoardShell title="生产进度看板" :status="status">
    <BoardPanel title="工单执行进度" :period="scope" class="h-full" :icon="Odometer" :notice="notices.orders">
      <BoardOrders :rows="orders" layout="wide" />
    </BoardPanel>
  </BoardShell>
</template>
