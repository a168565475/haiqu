<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { FinanceSubject } from '@/types/financeSubjects';
import FactGrid from '../../shared/fact-grid.vue';
import { statusText } from '../../shared/status';
import { levelLabels, optionLabel } from '../subject-labels';
import type { SubjectEditor } from '../use-subject-editor';

/** 会计科目的详情、新增和编辑窗口 */
const props = defineProps<{ editor: SubjectEditor }>();
const {
  dialog,
  mode,
  title,
  record,
  latest,
  detailLoading,
  form,
  formError,
  fieldErrors,
  conflict,
  uncertain,
  submitting,
  rootId,
  roots,
  parents,
  rootTotal,
  parentTotal,
  optionLoading,
  optionError,
  pathPreview,
  loadOptions,
  retryOptions,
  changeLevel,
  changeRoot,
  closeDialog,
  save,
  compareLatest,
  acceptLatest
} = props.editor;

// 二级时费用类型就是上级，三级时只是用来筛一级科目
const rootRules = computed(() =>
  form.level === 2 ? [{ required: true, message: '请选择费用类型', trigger: 'change' }] : []
);
const parentRules = [{ required: true, message: '请选择一级科目', trigger: 'change' }];
const nameRules = [{ required: true, whitespace: true, message: '请填写科目名称', trigger: 'blur' }];

function facts(row: FinanceSubject) {
  return [
    { label: '费用类型', value: row.path_names[0] },
    { label: '一级科目', value: row.path_names[1] },
    { label: '自身状态', value: statusText(row.status) },
    { label: '下级 / 完整路径数', value: `${row.child_count} / ${row.affected_path_count}` },
    { label: '完整路径', value: row.full_path, wide: true }
  ];
}
</script>

<template>
  <AppWindowDialog
    v-model="dialog"
    :title="title"
    :width="mode === 'detail' ? 640 : 860"
    :min-width="280"
    :before-close="closeDialog"
    :close-on-click-modal="false"
    :minimizable="false"
    destroy-on-close
  >
    <div v-loading="detailLoading" class="min-h-80px flex-col gap-12px">
      <ElAlert v-if="formError" :title="formError" type="error" :closable="false" show-icon />
      <ElAlert
        v-if="uncertain"
        title="提交结果尚未确认，输入已保留。请重试原提交，不会重复创建。"
        type="warning"
        :closable="false"
      />

      <template v-if="mode === 'detail' && record">
        <div class="flex-y-center gap-12px">
          <h2 class="text-16px font-600">{{ record.name }}</h2>
          <span class="text-secondary">{{ levelLabels[record.level - 1] }}</span>
          <StatusTag
            :label="record.effective_status === 'ACTIVE' ? '有效启用' : '有效停用'"
            :tone="record.effective_status === 'ACTIVE' ? 'done' : 'neutral'"
          />
        </div>
        <FactGrid :facts="facts(record)" />
        <p class="text-secondary">
          {{ record.blocked_by_ancestor || '完整路径区分同名科目；父级停用时，下级不能用于新业务。' }}
        </p>
      </template>

      <template v-else-if="mode !== 'detail' && (mode === 'create' || record)">
        <ElForm
          :ref="editor.formRef"
          :model="form"
          label-position="top"
          class="field-grid"
          :disabled="submitting || uncertain"
          @submit.prevent="save"
        >
          <ElFormItem label="维护层级">
            <ElSelect v-model="form.level" aria-label="科目层级" :disabled="mode === 'edit'" @change="changeLevel">
              <ElOption v-for="(label, index) in levelLabels" :key="label" :label="label" :value="index + 1" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem
            v-if="form.level > 1"
            label="费用类型"
            :prop="form.level === 2 ? 'parent_id' : undefined"
            :rules="rootRules"
            required
          >
            <ElInput v-if="mode === 'edit'" :model-value="record?.path_names[0]" readonly aria-label="科目费用类型" />
            <ElSelect
              v-else
              v-model="rootId"
              aria-label="科目费用类型"
              :loading="optionLoading.root"
              @change="changeRoot"
            >
              <ElOption
                v-for="node in roots"
                :key="node.id"
                :value="node.id"
                :label="optionLabel(node)"
                :disabled="node.effective_status === 'INACTIVE'"
              />
              <template v-if="roots.length < rootTotal" #footer>
                <ElButton link type="primary" :loading="optionLoading.root" @click="loadOptions('root', true)">
                  加载更多费用类型
                </ElButton>
              </template>
            </ElSelect>
          </ElFormItem>
          <ElFormItem
            v-if="form.level === 3"
            label="一级科目"
            prop="parent_id"
            :rules="parentRules"
            :error="fieldErrors.parent_id"
          >
            <ElInput v-if="mode === 'edit'" :model-value="record?.path_names[1]" readonly aria-label="科目一级分类" />
            <ElSelect
              v-else
              v-model="form.parent_id"
              aria-label="科目一级分类"
              :disabled="!rootId"
              :loading="optionLoading.parent"
            >
              <ElOption
                v-for="node in parents"
                :key="node.id"
                :value="node.id"
                :label="optionLabel(node)"
                :disabled="node.effective_status === 'INACTIVE'"
              />
              <template v-if="parents.length < parentTotal" #footer>
                <ElButton link type="primary" :loading="optionLoading.parent" @click="loadOptions('parent', true)">
                  加载更多一级科目
                </ElButton>
              </template>
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="科目名称" prop="name" :rules="nameRules" :error="fieldErrors.name">
            <ElInput v-model="form.name" maxlength="100" aria-label="科目名称" />
          </ElFormItem>
          <ElFormItem label="自身状态" :error="fieldErrors.status">
            <ElRadioGroup v-model="form.status">
              <ElRadio value="ACTIVE">启用</ElRadio>
              <ElRadio value="INACTIVE">停用</ElRadio>
            </ElRadioGroup>
          </ElFormItem>
        </ElForm>
        <ElAlert v-if="optionError" :title="optionError" type="error" :closable="false">
          <ElButton link type="primary" @click="retryOptions">重试选项</ElButton>
        </ElAlert>
        <p>
          <span class="text-secondary">完整路径：</span>
          <strong class="font-500">{{ pathPreview }}</strong>
        </p>
        <p class="text-secondary">
          父级停用后下级不可用于新业务；恢复父级不改变子项自身启停。已有层级不移动，有下级或引用时不可删除。
        </p>
        <div v-if="conflict && record">
          <ElButton @click="compareLatest">查看最新版本并比较</ElButton>
        </div>
        <section v-if="latest" class="flex-col gap-8px border-1 border-line rounded-8px border-solid p-12px">
          <strong class="font-600">服务器最新版本（当前输入保留）</strong>
          <p>{{ latest.full_path }} · {{ statusText(latest.status) }} · {{ latest.affected_path_count }} 条完整路径</p>
          <div><ElButton @click="acceptLatest">已比较，保留当前输入继续修改</ElButton></div>
        </section>
      </template>
    </div>
    <template #footer>
      <ElButton :disabled="submitting || uncertain" @click="closeDialog()">
        {{ mode === 'detail' ? '关闭' : '取消' }}
      </ElButton>
      <ElButton
        v-if="mode !== 'detail'"
        type="primary"
        :loading="submitting"
        :disabled="detailLoading || (mode === 'edit' && !record)"
        @click="save"
      >
        {{ uncertain ? '重试原提交' : '保存科目' }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
