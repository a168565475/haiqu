<script setup lang="ts">
import { watch } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import RowActions from '@/components/list/row-actions.vue';
import { useCategoryManager } from '../use-category-manager';

const { canAdd, canChange } = defineProps<{ canAdd: boolean; canChange: boolean }>();
const emit = defineEmits<{ changed: [] }>();
const visible = defineModel<boolean>({ required: true });

const manager = useCategoryManager(() => emit('changed'));
const { categories, emptyNames, loading, busy, error, load, create, rename, remove, removeName } = manager;

const actions = (nameCount: number) => [
  { key: 'rename' as const, label: '改名' },
  {
    key: 'delete' as const,
    label: '删除',
    danger: true,
    disabled: nameCount > 0,
    title: nameCount ? '下面还有品名，不能删除' : undefined
  }
];

watch(
  visible,
  open => {
    if (open) load();
  },
  { immediate: true }
);
</script>

<template>
  <AppWindowDialog v-model="visible" title="维护主品类" :width="560" height="auto" :close-on-press-escape="!busy">
    <div class="flex-col gap-12px">
      <ElAlert v-if="error" type="error" :closable="false" show-icon>
        <template #title>
          {{ error }}
          <ElButton link type="primary" @click="load">重新加载</ElButton>
        </template>
      </ElAlert>
      <ElTable v-loading="loading || busy" :data="categories" max-height="420" row-key="id">
        <ElTableColumn prop="name" label="主品类" min-width="200" show-overflow-tooltip />
        <ElTableColumn prop="name_count" label="品名数" width="80" align="right" />
        <ElTableColumn v-if="canChange" label="操作" width="130">
          <template #default="{ row }">
            <RowActions
              :label="`${row.name}操作`"
              :actions="actions(row.name_count)"
              @select="$event === 'rename' ? rename(row.id) : remove(row.id)"
            />
          </template>
        </ElTableColumn>
      </ElTable>
      <section v-if="canChange && emptyNames.length" aria-label="没有产品的品名">
        <h3 class="pb-8px font-600">没有产品的品名</h3>
        <ul class="flex flex-wrap gap-8px">
          <li v-for="item in emptyNames" :key="item.id">
            <ElTag type="info" closable :disable-transitions="true" @close="removeName(item)">
              {{ item.category_name }} / {{ item.name }}
            </ElTag>
          </li>
        </ul>
      </section>
    </div>
    <template #footer>
      <ElButton :disabled="busy" @click="visible = false">关闭</ElButton>
      <ElButton v-if="canAdd" type="primary" :icon="Plus" :disabled="loading || busy" @click="create">
        新增主品类
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
