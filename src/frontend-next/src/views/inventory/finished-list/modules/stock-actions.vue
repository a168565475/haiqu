<script setup lang="ts">
import { ArrowDown, Plus } from '@element-plus/icons-vue';
import type { DocGuide } from '@/components/guide/doc-guide';
import DocGuideEntry from '@/components/guide/doc-guide-entry.vue';
import type { StockGuideValue } from '../stock-guides';

/** 库存汇总和待确认入库两栏共用的页头按钮 */
defineProps<{ canConfigure: boolean; canInbound: boolean; canDirect: boolean; guides: DocGuide<StockGuideValue>[] }>();
const emit = defineEmits<{
  configure: [kind: 'warehouse' | 'location'];
  inbound: [];
  /** 不在生产任务单里的成品，只有仓库能直接入库 */
  offTask: [];
  guide: [value: StockGuideValue, key: string];
}>();
</script>

<template>
  <ElDropdown v-if="canConfigure" trigger="click" @command="emit('configure', $event)">
    <ElButton>
      仓库配置
      <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
    </ElButton>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem command="warehouse">仓库信息</ElDropdownItem>
        <ElDropdownItem command="location">库位信息</ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
  <DocGuideEntry :guides="guides" @pick="(value, key) => emit('guide', value, key)" />
  <ElDropdown v-if="canDirect" trigger="click" @command="$event === 'task' ? emit('inbound') : emit('offTask')">
    <ElButton type="primary" :icon="Plus">
      成品入库
      <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
    </ElButton>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem command="task">生产任务单</ElDropdownItem>
        <ElDropdownItem command="off-task">不在任务单里</ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
  <ElButton v-else-if="canInbound" type="primary" :icon="Plus" @click="emit('inbound')">成品入库</ElButton>
</template>
