<script setup lang="ts">
import { computed } from 'vue';
import { DataLine, List, Odometer, PieChart, Stamp, TrendCharts, User } from '@element-plus/icons-vue';
import { employeeColumns, qualityColumns, taskColumns } from '../columns';
import BoardChart from '../modules/board-chart.vue';
import BoardMetrics from '../modules/board-metrics.vue';
import BoardOrders from '../modules/board-orders.vue';
import BoardPanel from '../modules/board-panel.vue';
import BoardRing from '../modules/board-ring.vue';
import BoardShell from '../modules/board-shell.vue';
import BoardTable from '../modules/board-table.vue';
import { employeeRows, noReports, qualityRows } from '../production-view';
import { useProductionBoard } from '../use-production-board';

const { status, metrics, orders, scope, tasks, output, defects, reports, quality, notices } = useProductionBoard();
const employees = computed(() => employeeRows(reports.value));
const receipts = computed(() => qualityRows(quality.value));
</script>

<template>
  <BoardShell title="产线大屏" :status="status">
    <div class="board-grid">
      <BoardPanel title="外发不良原因" period="本月" :icon="PieChart" :notice="notices.reasons">
        <BoardRing :rows="defects.reasons" label="本月外发回货各不良原因的数量分布" />
      </BoardPanel>
      <BoardMetrics :items="metrics" />
      <BoardPanel title="工单执行进度" :period="scope" :icon="Odometer" :notice="notices.orders">
        <BoardOrders :rows="orders" layout="narrow" />
      </BoardPanel>
      <BoardPanel title="外发不良分析" period="本月" :icon="TrendCharts" :notice="notices.checks">
        <BoardChart :option="defects.trend" label="本月外发回货不良数及不良率趋势" />
      </BoardPanel>
      <BoardPanel title="外发质检信息" :icon="Stamp" :notice="notices.quality">
        <BoardTable :columns="qualityColumns" :rows="receipts" empty="暂无外发回货" />
      </BoardPanel>
      <BoardPanel title="人员生产统计" :icon="User" :notice="notices.reports">
        <BoardTable :columns="employeeColumns" :rows="employees" :empty="noReports(reports, '本月')" />
      </BoardPanel>
      <div class="board-bottom">
        <BoardPanel title="工序报工分析" period="本月" :icon="DataLine" :notice="notices.output">
          <BoardChart :option="output.trend" :today="output.today" label="本月报工数量趋势" />
        </BoardPanel>
        <BoardPanel title="任务执行进度" :period="scope" :icon="List" :notice="notices.tasks">
          <BoardTable :columns="taskColumns" :rows="tasks" empty="没有已排产、未完成的工序" />
        </BoardPanel>
      </div>
    </div>
  </BoardShell>
</template>
