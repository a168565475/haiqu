<script setup lang="ts">
import { computed } from 'vue';
import { Box, Download, Medal, PieChart, Switch, Upload } from '@element-plus/icons-vue';
import { fetchWarehouseBoard } from '@/api/boards';
import type { BoardSection, WarehouseBoardMovements } from '@/types/boards';
import { movementTrendOption } from '../chart-options';
import { movementColumns, stockColumns } from '../columns';
import BoardChart from '../modules/board-chart.vue';
import BoardMetrics from '../modules/board-metrics.vue';
import BoardPanel from '../modules/board-panel.vue';
import BoardRanking from '../modules/board-ranking.vue';
import BoardRing from '../modules/board-ring.vue';
import BoardShell from '../modules/board-shell.vue';
import BoardTable from '../modules/board-table.vue';
import { useBoard } from '../use-board';
import { materialRanking, movementRows, stockAges, stockRows, warehouseMetrics } from '../warehouse-view';

const { data, status, blocked } = useBoard(fetchWarehouseBoard);
const stock = computed(() => data.value?.stock);
const inbound = computed(() => data.value?.inbound);
const outbound = computed(() => data.value?.outbound);

const metrics = computed(() => warehouseMetrics(data.value));
const inboundTrend = computed(() => movementTrendOption('入库', inbound.value?.data?.daily ?? []));
const outboundTrend = computed(() => movementTrendOption('出库', outbound.value?.data?.daily ?? []));
const inboundRanking = computed(() => materialRanking(inbound.value?.data));
const outboundRanking = computed(() => materialRanking(outbound.value?.data));
const ages = computed(() => stockAges(stock.value?.data));
const stockItems = computed(() => stockRows(stock.value?.data));
const flows = computed(() =>
  movementRows(inbound.value && outbound.value ? { inbound: inbound.value, outbound: outbound.value } : undefined)
);

function monthNotice(section: BoardSection<WarehouseBoardMovements> | undefined, action: '入库' | '出库') {
  const reason = blocked(section, `${action}记录`);
  if (reason) return reason;
  if (section?.data?.ranking.length) return '';
  const latest = section?.data?.recent[0]?.date;
  return latest ? `本月暂无${action}，最近一次是 ${latest.slice(5)}` : `本月暂无${action}`;
}

const notices = computed(() => ({
  stock: blocked(stock.value, '材料库存'),
  inbound: monthNotice(inbound.value, '入库'),
  outbound: monthNotice(outbound.value, '出库'),
  // 入库、出库只要能看一样，流水就显示能看的那部分
  flow: blocked(inbound.value, '出入库记录') && blocked(outbound.value, '出入库记录')
}));
</script>

<template>
  <BoardShell title="仓库大屏" :status="status">
    <div class="board-grid">
      <BoardPanel title="材料出库统计" period="本月，按笔数" :icon="Upload" :notice="notices.outbound">
        <BoardChart :option="outboundTrend" label="本月材料出库笔数及增长率趋势" />
      </BoardPanel>
      <BoardMetrics :items="metrics" />
      <BoardPanel title="材料入库统计" period="本月，按笔数" :icon="Download" :notice="notices.inbound">
        <BoardChart :option="inboundTrend" label="本月材料入库笔数及增长率趋势" />
      </BoardPanel>
      <BoardPanel title="出库材料排行" period="本月，按笔数" :icon="Medal" :notice="notices.outbound">
        <BoardRanking :rows="outboundRanking" label="出库材料笔数排行" />
      </BoardPanel>
      <BoardPanel title="呆滞库存分布" period="距最近入库，按种数" :icon="PieChart" :notice="notices.stock">
        <BoardRing :rows="ages" label="各库龄段的材料种数" empty="暂无库存" />
      </BoardPanel>
      <BoardPanel title="入库材料排行" period="本月，按笔数" :icon="Medal" :notice="notices.inbound">
        <BoardRanking :rows="inboundRanking" label="入库材料笔数排行" />
      </BoardPanel>
      <div class="board-bottom">
        <BoardPanel title="实时库存统计" period="原材料和半成品" :icon="Box" :notice="notices.stock">
          <BoardTable :columns="stockColumns" :rows="stockItems" empty="暂无库存" />
        </BoardPanel>
        <BoardPanel title="出入库流水" period="原材料和半成品" :icon="Switch" :notice="notices.flow">
          <BoardTable :columns="movementColumns" :rows="flows" empty="暂无出入库记录" />
        </BoardPanel>
      </div>
    </div>
  </BoardShell>
</template>
