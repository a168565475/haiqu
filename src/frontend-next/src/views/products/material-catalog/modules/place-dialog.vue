<script setup lang="ts">
import { ref } from 'vue';
import type { TableInstance } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ListSearch from '@/components/list/list-search.vue';
import type { MaterialCatalogSummary, MaterialPlace } from '@/types/materialCatalog';
import { usePlaceBatch } from '../use-place-batch';

/** 勾一批品名，一起设放在哪个仓、几楼 */
const { places } = defineProps<{ places: MaterialPlace[] }>();
const emit = defineEmits<{ closed: [ids: Set<string>] }>();
const batch = usePlaceBatch();
const { visible, loading, saving, error, rows, search, onlyMissing, selected, place, changed, ready } = batch;
defineExpose({ open: batch.open });

const table = ref<TableInstance>();
const pickRow = (row: MaterialCatalogSummary) => table.value?.toggleRowSelection(row);

async function submit() {
  const label = places.find(item => item.id === place.value)?.label ?? '';
  if (await batch.submit(label)) table.value?.clearSelection();
}
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="设品名放在几楼"
    width="640px"
    :height="600"
    destroy-on-close
    @closed="emit('closed', changed)"
  >
    <div class="flex-col gap-12px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <div class="flex-y-center gap-16px">
        <ListSearch v-model="search" class="w-240px!" label="搜索品名" placeholder="搜索品名" />
        <ElCheckbox v-model="onlyMissing" class="!mr-0">只看没设的</ElCheckbox>
      </div>
      <ElTable
        ref="table"
        v-loading="loading"
        :data="rows"
        row-key="id"
        max-height="400"
        empty-text="没有品名"
        @row-click="pickRow"
        @selection-change="selected = $event"
      >
        <ElTableColumn type="selection" width="44" reserve-selection />
        <ElTableColumn label="品名" prop="name" min-width="260" />
        <ElTableColumn label="放在" min-width="180">
          <template #default="{ row }">{{ row.place || '—' }}</template>
        </ElTableColumn>
      </ElTable>
    </div>
    <template #footer>
      <div class="flex-y-center gap-12px">
        <span class="mr-auto">已选 {{ selected.length }} 样</span>
        <ElSelect
          v-model="place"
          class="w-200px!"
          filterable
          placeholder="选择仓库和楼层"
          aria-label="放在哪"
          :disabled="saving"
        >
          <ElOption v-for="item in places" :key="item.id" :label="item.label" :value="item.id" />
        </ElSelect>
        <ElButton type="primary" data-testid="save-places" :loading="saving" :disabled="!ready" @click="submit">
          保存
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
