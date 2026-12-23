<script setup lang="ts">
import { computed } from 'vue';
import { DataLine, List, Medal, Odometer, PieChart, Timer, TrendCharts } from '@element-plus/icons-vue';
import { taskColumns, workReportColumns } from '../columns';
import BoardChart from '../modules/board-chart.vue';
import BoardMetrics from '../modules/board-metrics.vue';
import BoardOrders from '../modules/board-orders.vue';
import BoardPanel from '../modules/board-panel.vue';
import BoardRanking from '../modules/board-ranking.vue';
import BoardRing from '../modules/board-ring.vue';
import BoardShell from '../modules/board-shell.vue';
import BoardTable from '../modules/board-table.vue';
import { employeeRanking, reportRows } from '../production-view';
import { useProductionBoard } from '../use-production-board';

const { status, metrics, orders, scope, tasks, output, defects, reports, notices } = useProductionBoard();
const ranking = computed(() => employeeRanking(reports.value));
const recent = computed(() => reportRows(reports.value));
</script>

<template>
  <BoardShell title="生产中控大屏" :status="status">
    <div class="board-grid">
      <BoardPanel title="员工报工排行" period="本月" :icon="Medal" :notice="notices.output">
        <BoardRanking :rows="ranking" label="员工报工排行" />
      </BoardPanel>
      <BoardMetrics :items="metrics" />
      <BoardPanel title="外发不良分析" period="本月" :icon="TrendCharts" :notice="notices.checks">
        <BoardChart :option="defects.trend" label="本月外发回货不良数及不良率趋势" />
      </BoardPanel>
      <BoardPanel title="工单产出分析" period="本月" :icon="DataLine" :notice="notices.output">
        <BoardChart :option="output.trend" :today="output.today" label="本月报工数量趋势" />
      </BoardPanel>
      <BoardPanel title="实时报工数据" period="今日" :icon="Timer" :notice="notices.recent">
        <BoardTable :columns="workReportColumns" :rows="recent" :interval="2200" />
      </BoardPanel>
      <BoardPanel title="外发不良原因" period="本月" :icon="PieChart" :notice="notices.reasons">
        <BoardRing :rows="defects.reasons" label="本月外发回货各不良原因的数量分布" />
      </BoardPanel>
      <div class="board-bottom">
        <BoardPanel title="工单执行进度" :period="scope" :icon="Odometer" :notice="notices.orders">
          <BoardOrders :rows="orders" />
        </BoardPanel>
        <BoardPanel title="任务执行进度" :period="scope" :icon="List" :notice="notices.tasks">
          <BoardTable :columns="taskColumns" :rows="tasks" empty="没有已排产、未完成的工序" />
        </BoardPanel>
      </div>
    </div>
  </BoardShell>
</template>
