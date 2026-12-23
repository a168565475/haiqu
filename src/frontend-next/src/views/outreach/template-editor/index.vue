<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { formatDateTime } from '@/utils/format';
import DetailHeader from '@/components/page/detail-header.vue';
import PageState from '@/components/page/page-state.vue';
import { templateTone } from '../template-list/template-status';
import { templateStatusLabel } from '../templateDisplay';
import IssuePanel from './modules/issue-panel.vue';
import LetterEditor from './modules/letter-editor.vue';
import SettingsPanel from './modules/settings-panel.vue';
import StepList from './modules/step-list.vue';
import { provideTemplateEditor, useTemplateEditor } from './use-template-editor';

const router = useRouter();
const editorState = useTemplateEditor();
provideTemplateEditor(editorState);
const { canView, canApprove, canCopy, loading, busy, errorMessage, saveError, detail, errors, load, act, copy } =
  editorState;

const facts = computed(() => {
  const current = detail.value;
  if (!current) return [];
  return [
    { label: '版本', value: current.version },
    ...(current.approved_at
      ? [{ label: '审定', value: `${current.approved_by_name || '系统'} 于 ${formatDateTime(current.approved_at)}` }]
      : [])
  ];
});

const back = () => router.push({ name: 'outreach-templates' });

onMounted(() => {
  if (canView.value) load();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看开发信模板" :image-size="72" />
  <PageState v-else :loading="loading" :error="errorMessage" error-title="模板加载失败" @retry="load">
    <section v-if="detail" class="editor-page" aria-label="编辑开发信模板">
      <DetailHeader
        class="shrink-0"
        :title="detail.name"
        :status="{ label: templateStatusLabel[detail.status], tone: templateTone[detail.status] }"
        :facts="facts"
      >
        <template #actions>
          <ElButton @click="back">返回</ElButton>
          <ElButton :loading="loading" @click="load">刷新</ElButton>
          <ElButton v-if="canCopy" :disabled="busy" @click="copy">复制为新版本</ElButton>
          <ElButton
            v-if="!detail.approved_at && canApprove"
            type="primary"
            data-testid="approve"
            :disabled="busy || errors.length > 0"
            :title="errors.length ? '还有问题没解决' : ''"
            @click="act('approve')"
          >
            审定
          </ElButton>
          <ElButton
            v-if="detail.status === 'APPROVED' && canApprove"
            type="primary"
            data-testid="activate"
            :disabled="busy"
            @click="act('activate')"
          >
            启用
          </ElButton>
          <ElButton
            v-if="detail.status === 'ACTIVE' && canApprove"
            data-testid="deactivate"
            :disabled="busy"
            @click="act('deactivate')"
          >
            停用
          </ElButton>
        </template>
      </DetailHeader>
      <ElAlert
        v-if="detail.is_sample"
        class="shrink-0"
        type="warning"
        show-icon
        :closable="false"
        title="示例，不能用于正式发信"
      />
      <ElAlert
        v-if="saveError"
        class="shrink-0"
        data-testid="save-error"
        type="error"
        show-icon
        :title="saveError"
        @close="saveError = ''"
      />
      <div class="editor-grid">
        <aside class="editor-side">
          <StepList />
          <IssuePanel />
          <SettingsPanel />
        </aside>
        <LetterEditor />
      </div>
    </section>
    <template #actions><ElButton @click="back">返回列表</ElButton></template>
  </PageState>
</template>

<style scoped lang="scss">
.editor-page {
  display: flex;
  height: 100%;
  flex-direction: column;
  gap: 12px;
}

.editor-grid {
  display: grid;
  min-height: 0;
  flex: 1;
  grid-template-columns: 272px minmax(0, 1fr);
  gap: 12px;
}

.editor-side {
  display: flex;
  min-height: 0;
  flex-direction: column;
  gap: 12px;
  overflow: auto;

  > * {
    flex: none;
  }
}

@media (max-width: 1100px) {
  .editor-grid {
    display: flex;
    flex-direction: column;
    overflow: auto;

    > * {
      flex: none;
      overflow: visible;
    }
  }
}
</style>
