<script setup lang="ts">
import { onMounted } from 'vue';
import { Plus, Refresh } from '@element-plus/icons-vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import KeyDialog from './modules/key-dialog.vue';
import KeyTable from './modules/key-table.vue';
import ModelPanel from './modules/model-panel.vue';
import UsagePanel from './modules/usage-panel.vue';
import { useAiKeys } from './use-ai-keys';
import { useAiSettings } from './use-ai-settings';

const state = useAiSettings();
const { canView, canEdit, loading, errorMessage, page, form, load } = state;
const keysState = useAiKeys(state);
const { openKeyDialog } = keysState;

onMounted(() => {
  if (canView.value) load();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看 AI 模型设置" :image-size="72" />
  <PageState v-else :loading="loading" :error="errorMessage" error-title="AI 模型设置加载失败" @retry="load">
    <section class="h-full flex-col gap-12px overflow-auto" aria-label="AI 模型设置">
      <header class="flex-y-center shrink-0 justify-between">
        <h1 class="text-20px font-600 leading-28px">AI 模型设置</h1>
        <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      </header>
      <template v-if="page">
        <PagePanel v-if="form.provider === 'openai'" title="API Key" flush class="shrink-0">
          <template #actions>
            <ElButton v-if="canEdit" type="primary" :icon="Plus" @click="openKeyDialog('add')">添加 Key</ElButton>
          </template>
          <KeyTable :state="state" :keys-state="keysState" />
        </PagePanel>
        <div class="settings-grid">
          <ModelPanel :state="state" />
          <UsagePanel :page="page" />
        </div>
      </template>
    </section>
    <KeyDialog :keys-state="keysState" />
  </PageState>
</template>

<style scoped lang="scss">
.settings-grid {
  display: grid;
  flex: none;
  align-items: start;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 12px;
}

@media (max-width: 1100px) {
  .settings-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
