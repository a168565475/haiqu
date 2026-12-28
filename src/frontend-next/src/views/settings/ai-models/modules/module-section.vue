<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { Plus, Refresh } from '@element-plus/icons-vue';
import type { ModelClient } from '@/api/ai-models';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { providerName } from '../model-display';
import { useModelKeys } from '../use-model-keys';
import { useModelSettings } from '../use-model-settings';
import KeyDialog from './key-dialog.vue';
import KeyTable from './key-table.vue';
import ModelPanel from './model-panel.vue';
import UsagePanel from './usage-panel.vue';
import WritingPanel from './writing-panel.vue';

const props = defineProps<{ title: string; client: ModelClient; canEdit: boolean }>();
const state = useModelSettings(props.client, props.canEdit);
const { loading, errorMessage, page, form, settingsDirty, load } = state;
const keysState = useModelKeys(props.client, state);
const { provider, openKeyDialog } = keysState;

/** 沿用获客的、用假模型的，都用不着自己的 Key */
const needsKeys = computed(
  () => form.provider === 'deepseek' || (form.provider === 'openai' && form.own_connection !== false)
);
/** 看的是已经保存、正在生效的那一家 */
const withoutKey = computed(() => {
  if (!page.value) return false;
  const { settings, keys } = page.value;
  if (settings.provider !== 'deepseek' && !settings.own_connection) return false;
  return !keys.some(key => key.is_active && key.provider === settings.provider);
});
const wayOut = computed(() => (page.value?.settings.provider === 'deepseek' ? '换回 OpenAI' : '改回沿用获客的'));

onMounted(() => load());
defineExpose({ hasChanges: () => props.canEdit && settingsDirty.value });
</script>

<template>
  <PageState :loading="loading" :error="errorMessage" :error-title="`${title}的模型设置加载失败`" @retry="load()">
    <section class="flex-col gap-12px" :aria-label="title">
      <header class="flex-y-center justify-between">
        <h2 class="text-16px font-600 leading-24px">{{ title }}</h2>
        <ElButton :icon="Refresh" :loading="loading" @click="load()">刷新</ElButton>
      </header>
      <template v-if="page">
        <ElAlert
          v-if="withoutKey"
          type="warning"
          show-icon
          :closable="false"
          :title="`${title}没有可用的 Key，现在用不了。请添加或启用一个，或者${wayOut}。`"
        />
        <WritingPanel v-if="page.settings.write_provider" :state="state" :client="client" />
        <PagePanel v-if="needsKeys" :title="`${providerName(provider)} 的 API Key`" flush>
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
