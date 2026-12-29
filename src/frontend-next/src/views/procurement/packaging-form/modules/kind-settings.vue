<script setup lang="ts">
import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { Plus } from '@element-plus/icons-vue';
import { savePackagingKinds } from '@/api/packagingKinds';
import type { PackagingKind } from '@/api/packagingKinds';
import { apiErrorMessage } from '@/utils/api-error';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';

/** 常用包材有哪几类、品名里有什么字算这一类 */
const emit = defineEmits<{ saved: [] }>();

interface KindDraft {
  key: number;
  name: string;
  keywords: string;
  excluded: string;
}
const visible = ref(false);
const saving = ref(false);
const error = ref('');
const rows = ref<KindDraft[]>([]);
let nextKey = 0;

function addRow(kind?: PackagingKind) {
  nextKey += 1;
  rows.value.push({
    key: nextKey,
    name: kind?.name ?? '',
    keywords: kind?.keywords.join('、') ?? '',
    excluded: kind?.excluded.join('、') ?? ''
  });
}
function open(kinds: PackagingKind[]) {
  rows.value = [];
  kinds.forEach(addRow);
  error.value = '';
  visible.value = true;
}
defineExpose({ open });

const words = (text: string) => [...new Set(text.split(/[、,，;；\s]+/).filter(Boolean))];
/** 没写认哪些字的，就按名称认 */
const kinds = computed<PackagingKind[]>(() =>
  rows.value
    .filter(row => row.name.trim())
    .map(row => ({
      name: row.name.trim(),
      keywords: words(row.keywords).length ? words(row.keywords) : [row.name.trim()],
      excluded: words(row.excluded)
    }))
);

async function save() {
  if (new Set(kinds.value.map(kind => kind.name)).size !== kinds.value.length) {
    error.value = '名称不能重复。';
    return;
  }
  saving.value = true;
  error.value = '';
  try {
    await savePackagingKinds(kinds.value);
    visible.value = false;
    ElMessage.success('常用包材已保存。');
    emit('saved');
  } catch (cause) {
    error.value = apiErrorMessage(cause, { fallback: '没有保存成功，请再试一次。' });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppWindowDialog v-if="visible" v-model="visible" title="常用包材" width="760px" :close-on-click-modal="false">
    <div class="flex-col gap-12px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <ElTable :data="rows" row-key="key" empty-text="还没有常用包材">
        <ElTableColumn label="名称" width="160">
          <template #default="{ row, $index }">
            <ElInput v-model="row.name" maxlength="50" :disabled="saving" :aria-label="`第 ${$index + 1} 行名称`" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="品名里有这些字就算" min-width="220">
          <template #default="{ row, $index }">
            <ElInput
              v-model="row.keywords"
              placeholder="几个词用顿号隔开"
              :disabled="saving"
              :aria-label="`第 ${$index + 1} 行认哪些字`"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="有这些字不算" min-width="180">
          <template #default="{ row, $index }">
            <ElInput
              v-model="row.excluded"
              placeholder="选填"
              :disabled="saving"
              :aria-label="`第 ${$index + 1} 行不算哪些字`"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="72">
          <template #default="{ row }">
            <ElButton link type="danger" :disabled="saving" @click="rows = rows.filter(item => item !== row)">
              删除
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
      <div><ElButton :icon="Plus" :disabled="saving" @click="addRow()">加一类</ElButton></div>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" data-testid="save-kinds" :loading="saving" :disabled="!kinds.length" @click="save">
        保存
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
