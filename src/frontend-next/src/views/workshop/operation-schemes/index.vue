<script setup lang="ts">
import { computed, nextTick, onMounted, useTemplateRef } from 'vue';
import { CopyDocument, Edit, Guide, Plus, Refresh, Search } from '@element-plus/icons-vue';
import { suggestScheme } from '../wage-form/suggest-scheme';
import SchemeEditor from './scheme-editor.vue';
import { operationLabel, useSchemeBoard } from './use-scheme-board';
import type { EditorTarget } from './use-scheme-editor';

/** 工价方案卡片：看、选用、编辑、复制、新建。生产配置和新建工价共用 */
const props = defineProps<{
  /** 新建工价时只看当前工艺 */
  craftId?: string;
  /** 现在选用的方案 */
  selected?: string;
  selectable?: boolean;
  /** 正在定工价的产品，用来看有没有对得上的方案 */
  productName?: string;
}>();
const emit = defineEmits<{ select: [name: string]; changed: [name: string]; editing: [open: boolean] }>();
defineOptions({ name: 'OperationSchemes' });

const board = useSchemeBoard(props.craftId);
const { canView, canEdit, crafts, craftId: currentCraft, craft, isTube, shown, cards, keyword, loading, error } = board;
const editor = useTemplateRef<InstanceType<typeof SchemeEditor>>('editor');
const region = useTemplateRef<HTMLElement>('region');
const ready = computed(() => canEdit.value && Boolean(craft.value));
const names = computed(() => cards.value.map(card => card.name));
const product = computed(() => props.productName?.trim() ?? '');
const matched = computed(() => suggestScheme(product.value, names.value));
/** 名称还没人用过时，新建就先填上产品名 */
const suggestedName = computed(() => (names.value.includes(product.value) ? '' : product.value));

function edit(options: Partial<EditorTarget> = {}, guide = false) {
  if (!craft.value) return;
  editor.value?.open({ craftId: craft.value.id, craftName: craft.value.name, tube: isTube.value, ...options }, guide);
}

/** 存完停在刚才的方案上，不用再找一遍 */
async function saved(name: string, created: boolean) {
  emit('changed', name);
  // 定工价时新建的就是要用的，不用再回来找
  if (props.selectable && created) {
    emit('select', name);
    return;
  }
  await board.load();
  show(name);
}

async function show(name: string | undefined) {
  if (!name) return;
  await nextTick();
  const card = [...(region.value?.querySelectorAll<HTMLElement>('[data-scheme]') ?? [])].find(
    item => item.dataset.scheme === name
  );
  card?.scrollIntoView?.({ block: 'nearest' });
}

onMounted(async () => {
  await board.load();
  show(props.selected);
});
</script>

<template>
  <section class="h-full min-h-0 flex-col" aria-label="工价方案和工序">
    <p v-if="!canView" class="p-20px text-secondary">无权查看工序，请联系管理员。</p>
    <template v-else>
      <div class="flex-y-center shrink-0 flex-wrap gap-8px px-16px py-12px">
        <ElRadioGroup
          v-if="!craftId && crafts.length > 1"
          :model-value="currentCraft"
          aria-label="工艺"
          @update:model-value="board.changeCraft(String($event))"
        >
          <ElRadioButton v-for="item in crafts" :key="item.id" :value="item.id">{{ item.name }}</ElRadioButton>
        </ElRadioGroup>
        <ElInput
          v-model="keyword"
          class="w-200px!"
          clearable
          :prefix-icon="Search"
          :placeholder="isTube ? '搜工序' : '搜方案或工序'"
          aria-label="搜索方案或工序"
        />
        <ElButton :icon="Refresh" :loading="loading" @click="board.load">刷新</ElButton>
        <template v-if="ready">
          <ElButton class="ml-auto!" :icon="Guide" @click="edit({}, true)">
            {{ isTube ? '教我加工序' : '教我建方案' }}
          </ElButton>
          <ElButton
            v-if="!selectable"
            type="primary"
            :icon="isTube ? Edit : Plus"
            data-testid="scheme-new"
            @click="edit()"
          >
            {{ isTube ? '管理工序' : '新建方案' }}
          </ElButton>
        </template>
      </div>

      <div ref="region" v-loading="loading" class="min-h-0 flex-1 overflow-auto px-16px pb-16px">
        <div v-if="error" class="flex-y-center gap-8px" role="alert">
          {{ error }}
          <ElButton @click="board.load">重试</ElButton>
        </div>
        <p v-else-if="!loading && !shown.length && (cards.length || !selectable)" class="py-24px text-secondary">
          {{ cards.length ? '没有找到，换个词试试。' : `还没有${isTube ? '工序' : '方案'}，点右上角的按钮建一个。` }}
        </p>
        <div class="scheme-grid" :class="{ 'is-tube': isTube }">
          <button
            v-if="selectable && ready && !loading && !error"
            type="button"
            class="scheme-card is-new"
            data-testid="scheme-new"
            @click="edit({ suggestedName })"
          >
            <span class="flex-y-center gap-6px text-15px font-600">
              <ElIcon><Plus /></ElIcon>
              新建方案
            </span>
            <span v-if="product && !matched">没有“{{ product }}”的方案，点这里新建</span>
          </button>
          <article
            v-for="card in shown"
            :key="card.name"
            class="scheme-card"
            :class="{ 'is-selected': selected && card.name === selected }"
            :data-scheme="card.name"
            data-testid="scheme-card"
          >
            <header v-if="!isTube" class="flex-y-center gap-4px">
              <h3 class="min-w-0 flex-1 truncate text-15px font-600" :title="card.name">
                {{ card.name || '未填方案名称' }}
              </h3>
              <template v-if="ready && card.name">
                <ElButton
                  link
                  type="primary"
                  :icon="Edit"
                  :aria-label="`编辑方案 ${card.name}`"
                  @click="edit({ name: card.name })"
                >
                  编辑
                </ElButton>
                <ElButton
                  link
                  type="primary"
                  :icon="CopyDocument"
                  :aria-label="`复制方案 ${card.name}`"
                  @click="edit({ copyFrom: card.name })"
                >
                  复制
                </ElButton>
              </template>
              <ElButton
                v-if="selectable && card.name"
                size="small"
                type="primary"
                :aria-label="`选用工价方案 ${card.name}`"
                @click="emit('select', card.name)"
              >
                选用
              </ElButton>
            </header>
            <ul class="flex flex-wrap gap-6px">
              <li v-for="row in card.operations" :key="row.id" class="operation">{{ operationLabel(row) }}</li>
            </ul>
            <footer v-if="!isTube" class="mt-auto text-13px text-secondary">
              {{ card.operations.length }} 道工序，
              <template v-if="card.total">做一件合计 ¥{{ card.total }}</template>
              <template v-if="card.total && card.unpriced">，{{ card.unpriced }} 道没定价</template>
              <template v-if="!card.total">还没定价</template>
            </footer>
          </article>
        </div>
      </div>
    </template>
    <SchemeEditor ref="editor" :names="names" @saved="saved" @editing="emit('editing', $event)" />
  </section>
</template>

<style scoped lang="scss">
.scheme-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr));
  gap: 12px;

  &.is-tube {
    grid-template-columns: 1fr;
  }
}

.scheme-card {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);

  &.is-selected {
    outline: 2px solid var(--erp-color-brand);
    outline-offset: -1px;
  }
}

.is-new {
  align-items: flex-start;
  justify-content: center;
  border: 1px dashed var(--erp-color-brand);
  color: var(--erp-color-brand);
  cursor: pointer;
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }
}

.operation {
  padding: 3px 8px;
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-hover);
  font-size: 13px;
  line-height: 20px;
  overflow-wrap: anywhere;
}
</style>
