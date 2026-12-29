<script setup lang="ts">
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { QuestionFilled } from '@element-plus/icons-vue';
import WorkshopConfigManager from '@/components/workshop/WorkshopConfigManager.vue';
import { useAuthStore } from '@/stores/auth';
import type { EditableResourceKind } from '@/types/workshopConfig';
import OperationSchemes from '../operation-schemes/index.vue';
import EmployeeRoster from '../employee-roster/index.vue';
import { cardDefinitions } from './config-cards';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const canViewGeneralConfig = computed(
  () => auth.user?.is_superuser || auth.hasPermission('workshop_config.view_workshop')
);
const cards = computed(() =>
  cardDefinitions.filter(
    card =>
      auth.user?.is_superuser ||
      (auth.hasPermission(card.permission) && (card.kind !== 'crafts' || canViewGeneralConfig.value))
  )
);
/** ?panel= 指定的配置没有权限或写错时，停在第一个能看的配置 */
const activeCard = computed(() => cards.value.find(card => card.kind === route.query.panel) ?? cards.value[0]);
const subtitle = computed(() => {
  const card = activeCard.value;
  if (!card) return '';
  if (canViewGeneralConfig.value) return `${card.description} ${card.source}`;
  return card.kind === 'employees' ? '添加、移除本车间员工，设置岗位。' : card.description;
});

function openManager(kind: EditableResourceKind) {
  router.push({ query: { ...route.query, panel: kind } });
}
</script>

<template>
  <section
    class="workshop-configuration h-full min-h-0 flex-col gap-12px"
    data-testid="workshop-configuration-page"
    aria-label="生产配置"
  >
    <header class="min-h-32px flex-y-center shrink-0 flex-wrap gap-x-16px gap-y-8px">
      <h1 class="text-20px font-600 leading-28px">生产配置</h1>
      <ElRadioGroup
        v-if="activeCard"
        :model-value="activeCard.kind"
        aria-label="生产车间配置入口"
        @update:model-value="openManager($event as EditableResourceKind)"
      >
        <ElRadioButton
          v-for="card in cards"
          :key="card.kind"
          :value="card.kind"
          :data-testid="`workshop-entry-${card.kind}`"
        >
          {{ card.title }}
        </ElRadioButton>
      </ElRadioGroup>
      <span class="text-secondary">{{ subtitle }}</span>
      <ElPopover v-if="canViewGeneralConfig" trigger="click" placement="bottom-end" :width="420">
        <template #reference>
          <ElButton class="ml-auto" :icon="QuestionFilled">配置说明</ElButton>
        </template>
        <div class="flex-col gap-8px">
          <p>
            车间为系统固定选项（金工、车缝、装配和敲布孔），不提供新增、编辑或停用；自动列出行政生产部员工，车间、岗位和主管在此设置。
          </p>
          <strong class="font-600">配置顺序</strong>
          <p>
            员工和厂内工艺只能选择固定车间；先维护员工和工艺，再维护工序。工序的类型与车间只从所选工艺计算，不可单独修改。
          </p>
        </div>
      </ElPopover>
    </header>

    <div v-if="activeCard" class="min-h-0 flex-1">
      <EmployeeRoster v-if="activeCard.kind === 'employees'" />
      <OperationSchemes v-else-if="activeCard.kind === 'operations'" />
      <WorkshopConfigManager v-else :key="activeCard.kind" :kind="activeCard.kind" />
    </div>
    <p v-else class="text-secondary">当前账号没有可维护的配置。</p>
  </section>
</template>

<style scoped lang="scss">
.workshop-configuration :deep(.manager) {
  padding: 0;
}
</style>
