<script setup lang="ts">
import { ArrowDown, Plus } from '@element-plus/icons-vue';

/** 库存汇总和待确认入库两栏共用的页头按钮 */
defineProps<{ canConfigure: boolean; canInbound: boolean }>();
const emit = defineEmits<{ configure: [kind: 'warehouse' | 'location']; inbound: [] }>();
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
  <ElButton v-if="canInbound" type="primary" :icon="Plus" @click="emit('inbound')">成品入库</ElButton>
</template>
