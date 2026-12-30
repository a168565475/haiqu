<script setup lang="ts">
import { defineAsyncComponent, nextTick, ref, useTemplateRef, watch } from 'vue';
import { Delete, Guide, Plus } from '@element-plus/icons-vue';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { rowTotal } from './scheme-rows';
import { useSchemeEditor } from './use-scheme-editor';
import type { EditorTarget } from './use-scheme-editor';

/** 工价方案的编辑窗口：工序、单价、次数在一张表里填，一次保存 */
const props = defineProps<{
  /** 这道工艺已有的方案，新建时用来看名称重不重 */
  names?: string[];
}>();
const emit = defineEmits<{ saved: [name: string, created: boolean]; editing: [open: boolean] }>();
/** 点了引导才加载 */
const SchemeGuide = defineAsyncComponent(() => import('./scheme-guide.vue'));

const editor = useSchemeEditor(
  (name, created) => emit('saved', name, created),
  () => props.names ?? []
);
const { visible, form, loading, saving, error, unreadable, priced, existing, duplicated, title, total, count } = editor;
const guiding = ref(false);
watch(visible, shown => emit('editing', shown));

const batchVisible = ref(false);
const batchText = ref('');
const batchInput = useTemplateRef<{ focus: () => void }>('batchInput');

async function toggleBatch() {
  batchVisible.value = !batchVisible.value;
  if (!batchVisible.value) return;
  await nextTick();
  batchInput.value?.focus();
}

function addBatch() {
  if (!editor.insertRows(batchText.value)) return;
  batchText.value = '';
  batchVisible.value = false;
}

/** 回车去下一行；在最后一行就新加一行 */
function handleEnter(event: Event, index: number) {
  if (!(event instanceof KeyboardEvent) || event.isComposing || event.keyCode === 229) return;
  if (index === form.rows.length - 1) {
    event.preventDefault();
    editor.addRow();
  } else focusTableInputBelow(event);
}

function open(target: EditorTarget, guide = false) {
  guiding.value = guide;
  batchVisible.value = false;
  batchText.value = '';
  return editor.open(target);
}
defineExpose({ open });
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    class="scheme-editor"
    :title="title"
    :width="820"
    :height="620"
    :close-on-click-modal="false"
    :before-close="editor.beforeClose"
    destroy-on-close
  >
    <div v-loading="loading" class="flex-col gap-12px">
      <div class="flex-y-center shrink-0 flex-wrap gap-8px">
        <template v-if="!existing">
          <label class="shrink-0" for="scheme-name">方案名称</label>
          <ElInput
            id="scheme-name"
            v-model="form.name"
            class="w-240px!"
            maxlength="200"
            data-testid="scheme-name"
            placeholder="比如 铁管五档椅"
          />
          <span
            v-if="duplicated"
            class="flex-y-center gap-4px text-danger"
            role="alert"
            data-testid="scheme-duplicated"
          >
            已有这个方案
            <ElButton link type="primary" @click="editor.openDuplicated">打开原来的</ElButton>
          </span>
        </template>
        <ElButton v-if="!guiding" :icon="Guide" @click="guiding = true">教我填</ElButton>
        <ElButton class="ml-auto!" :icon="Plus" data-testid="scheme-add-row" @click="editor.addRow">加一行</ElButton>
        <ElButton data-testid="scheme-batch" :aria-expanded="batchVisible" @click="toggleBatch">一次加多道</ElButton>
      </div>

      <div v-if="batchVisible" class="shrink-0 border-1 border-line rounded-8px border-solid p-12px">
        <label for="scheme-batch-text">
          {{ priced ? '一行一道工序，后面可以带单价和次数。Excel 里选中几列，直接粘过来。' : '一行一道工序。' }}
        </label>
        <ElInput
          id="scheme-batch-text"
          ref="batchInput"
          v-model="batchText"
          class="my-8px"
          type="textarea"
          :rows="5"
          data-testid="scheme-batch-text"
          :placeholder="priced ? '铆交叉 0.04 3\n组架 0.15\n套袋' : '冲孔\n弯管'"
        />
        <ElButton type="primary" plain :disabled="!batchText.trim()" @click="addBatch">加到表里</ElButton>
      </div>

      <ElTable
        :data="form.rows"
        row-key="key"
        class="scheme-rows"
        :max-height="440"
        data-testid="scheme-rows"
        @keydown.down="focusTableInputBelow"
      >
        <ElTableColumn type="index" label="序号" width="56" />
        <ElTableColumn label="工序" min-width="220">
          <template #default="{ row, $index }">
            <ElInput
              v-model="row.name"
              data-testid="scheme-row-name"
              aria-label="工序"
              maxlength="150"
              @paste="editor.pasteRows($event, $index)"
              @keydown.enter="handleEnter($event, $index)"
            />
          </template>
        </ElTableColumn>
        <template v-if="priced">
          <ElTableColumn label="单价（元）" width="120">
            <template #default="{ row, $index }">
              <ElInput
                v-model="row.price"
                data-testid="scheme-row-price"
                aria-label="单价"
                inputmode="decimal"
                @keydown.enter="handleEnter($event, $index)"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="每件做几次" width="120">
            <template #default="{ row, $index }">
              <ElInput
                v-model="row.times"
                data-testid="scheme-row-times"
                aria-label="每件做几次"
                inputmode="numeric"
                @keydown.enter="handleEnter($event, $index)"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="每件总价" width="108" align="right">
            <template #default="{ row }">
              <span data-testid="scheme-row-total">{{ rowTotal(row) || '—' }}</span>
            </template>
          </ElTableColumn>
        </template>
        <ElTableColumn label="操作" width="64" align="center">
          <template #default="{ row, $index }">
            <ElButton
              link
              type="danger"
              :icon="Delete"
              :aria-label="`删除${row.name || '这一行'}`"
              title="删除"
              @click="editor.removeRow($index)"
            />
          </template>
        </ElTableColumn>
      </ElTable>
      <p v-if="error" class="shrink-0 text-danger" role="alert">{{ error }}</p>
    </div>

    <template #footer>
      <div class="flex-y-center gap-8px">
        <span class="mr-auto" aria-live="polite">
          {{ count }} 道工序
          <template v-if="priced">
            ，做一件合计
            <strong class="text-16px font-600" data-testid="scheme-total">¥{{ total }}</strong>
          </template>
        </span>
        <ElButton :disabled="saving" @click="editor.beforeClose(() => (visible = false))">取消</ElButton>
        <ElButton
          type="primary"
          data-testid="scheme-save"
          :loading="saving"
          :disabled="loading || unreadable || duplicated"
          @click="editor.save"
        >
          保存
        </ElButton>
      </div>
    </template>
    <SchemeGuide v-if="guiding" :editor="editor" @close="guiding = false" />
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.scheme-rows :deep(.cell) {
  padding: 0 8px;
}
</style>
