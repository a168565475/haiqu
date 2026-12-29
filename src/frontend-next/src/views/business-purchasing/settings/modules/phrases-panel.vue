<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { ElMessageBox } from 'element-plus';
import { Search } from '@element-plus/icons-vue';
import { deletePhrase, fetchBizSettings, savePhrase } from '@/api/businessPurchasing';
import type { Phrase, PhraseKind } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { useSaving } from '../use-saving';

/** 录单时能直接挑的内容。录单新写的会自己进来，这里删掉不要的、改写错的 */
const phrases = defineModel<Phrase[]>({ required: true });
const { saving, run } = useSaving();
const KINDS: { value: PhraseKind; label: string }[] = [
  { value: 'PACKING', label: '包装方式' },
  { value: 'PRODUCT', label: '品名' },
  { value: 'SPEC', label: '规格' },
  { value: 'NOTE', label: '产品备注' }
];
const PAGE = 50;
const kind = ref<PhraseKind>('PACKING');
const label = ref('');
const words = ref('');
const page = ref(1);
watch([kind, label, words], () => (page.value = 1));

const labels = computed(() => [...new Set(phrases.value.filter(row => row.kind === 'SPEC').map(row => row.label))]);
const found = computed(() => {
  const wanted = words.value.trim().toLowerCase();
  return phrases.value.filter(
    row =>
      row.kind === kind.value &&
      (kind.value !== 'SPEC' || !label.value || row.label === label.value) &&
      row.text.toLowerCase().includes(wanted)
  );
});
const shown = computed(() => found.value.slice((page.value - 1) * PAGE, page.value * PAGE));
const count = (value: PhraseKind) => phrases.value.filter(row => row.kind === value).length;

const visible = ref(false);
const form = reactive({ id: '', label: '', text: '', is_default: false });
function open(row?: Phrase) {
  Object.assign(form, { id: '', label: label.value, text: '', is_default: false }, row);
  visible.value = true;
}
const reload = async () => {
  phrases.value = (await fetchBizSettings()).phrases;
};
async function save({ id, label: name, text, is_default }: typeof form) {
  const body = { kind: kind.value, label: name, text, is_default };
  if (!(await run(() => savePhrase(id, body), '已保存。'))) return;
  visible.value = false;
  await reload();
}
async function remove(row: Phrase) {
  const agreed = await ElMessageBox.confirm(row.text, '删除这一条？', {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning'
  }).catch(() => false);
  if (agreed && (await run(() => deletePhrase(row.id), '已删除，以前的订单不受影响。'))) await reload();
}
defineExpose({ open });
</script>

<template>
  <div class="flex flex-wrap items-center gap-12px px-16px py-10px">
    <ElRadioGroup v-model="kind" aria-label="哪一类">
      <ElRadioButton v-for="row in KINDS" :key="row.value" :value="row.value">
        {{ row.label }} {{ count(row.value) }}
      </ElRadioButton>
    </ElRadioGroup>
    <ElSelect
      v-if="kind === 'SPEC'"
      v-model="label"
      class="w-160px!"
      clearable
      placeholder="规格：全部"
      aria-label="哪一项规格"
    >
      <ElOption v-for="name in labels" :key="name" :label="name" :value="name" />
    </ElSelect>
    <ElInput
      v-model="words"
      class="w-240px!"
      clearable
      :prefix-icon="Search"
      placeholder="搜索"
      aria-label="搜索常用内容"
    />
  </div>
  <ElTable :data="shown" row-key="id">
    <ElTableColumn v-if="kind === 'SPEC'" label="规格" prop="label" width="130" />
    <ElTableColumn label="内容" min-width="480">
      <template #default="{ row }">
        <span class="whitespace-pre-wrap">{{ row.text }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="用过" width="90" align="right">
      <template #default="{ row }">{{ row.used_count }} 次</template>
    </ElTableColumn>
    <ElTableColumn v-if="kind === 'PACKING'" label="新单子默认" width="110" align="center">
      <template #default="{ row }">
        <ElRadio
          :model-value="row.is_default"
          :value="true"
          :aria-label="`默认用：${row.text}`"
          @change="save({ ...row, is_default: true })"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="130">
      <template #default="{ row }">
        <ElButton link type="primary" @click="open(row)">修改</ElButton>
        <ElButton link type="danger" @click="remove(row)">删除</ElButton>
      </template>
    </ElTableColumn>
    <template #empty>{{ words ? '没有找到' : '还没有' }}</template>
  </ElTable>
  <ElPagination
    v-if="found.length > PAGE"
    v-model:current-page="page"
    class="justify-end px-16px py-10px"
    :page-size="PAGE"
    :total="found.length"
    layout="total, prev, pager, next"
  />
  <AppWindowDialog
    v-model="visible"
    :title="`${form.id ? '修改' : '添加'}${KINDS.find(row => row.value === kind)?.label}`"
    :width="560"
  >
    <ElForm label-position="top" @submit.prevent="save(form)">
      <ElFormItem v-if="kind === 'SPEC'" label="哪一项规格" required>
        <ElSelect v-model="form.label" filterable allow-create default-first-option aria-label="规格名称">
          <ElOption v-for="name in labels" :key="name" :label="name" :value="name" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="内容" required>
        <ElInput v-model="form.text" type="textarea" :autosize="{ minRows: 2 }" maxlength="500" aria-label="内容" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="save(form)">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
