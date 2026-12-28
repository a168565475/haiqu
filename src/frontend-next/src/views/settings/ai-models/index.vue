<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { ElMessageBox } from 'element-plus';
import { modelClients } from '@/api/ai-models';
import { formatDateTime } from '@/utils/format';
import PageState from '@/components/page/page-state.vue';
import { useAuthStore } from '@/stores/auth';
import KeyPanel from './modules/key-panel.vue';
import ServicePanel from './modules/service-panel.vue';
import UsagePanel from './modules/usage-panel.vue';
import { useAiModels, useModelModule } from './use-ai-models';
import type { ModelModule } from './use-ai-models';

const auth = useAuthStore();
/** 获客、企业智能体由各自的权限决定看不看得到，看不到的连接口都不去读 */
const modules: ModelModule[] = [];
if (auth.hasPermission('ai_gateway.view_aisettings')) {
  const canEdit = auth.hasPermission('ai_gateway.change_aisettings');
  modules.push(useModelModule({ key: 'outreach', title: '获客', client: modelClients.outreach, canEdit }));
}
if (auth.hasPermission('assistant.manage_assistant'))
  modules.push(
    useModelModule({ key: 'assistant', title: '企业智能体', client: modelClients.assistant, canEdit: true })
  );

const state = useAiModels(modules);
const { saving, testing, dirty, editable, saveAll, testAll } = state;

const failed = computed(() => modules.filter(item => item.state.errorMessage.value));
const ready = computed(() => modules.some(item => item.state.page.value));
const firstLoading = computed(() => !ready.value && modules.some(item => item.state.loading.value));
const loadAll = () => modules.forEach(item => item.state.load());
/** 两块分别是谁最后改的 */
const changes = computed(() =>
  modules
    .filter(item => item.state.settings.value?.updated_by_name)
    .map(({ title, state: { settings } }) => {
      const { updated_by_name: name, updated_at: at } = settings.value!;
      return `${title}最后修改：${name}，${formatDateTime(at)}`;
    })
    .join('；')
);

onMounted(loadAll);

/** 在系统配置的窗口里打开时，关窗口前先问 */
async function canClose() {
  if (!dirty.value) return true;
  try {
    await ElMessageBox.confirm('有改动还没有保存，确定关闭吗？', '还没有保存', {
      type: 'warning',
      confirmButtonText: '不保存，关闭',
      cancelButtonText: '继续编辑'
    });
    return true;
  } catch {
    return false;
  }
}
defineExpose({ canClose });
</script>

<template>
  <section class="h-full flex-col gap-14px overflow-auto" aria-label="AI 模型">
    <header class="flex-y-center flex-none gap-8px">
      <h1 class="mr-auto text-20px font-600 leading-28px">AI 模型</h1>
      <template v-if="editable.length">
        <ElButton :loading="testing === 'all'" :disabled="saving || !!testing" @click="testAll">测试连接</ElButton>
        <ElButton
          type="primary"
          data-testid="save-ai"
          :loading="saving"
          :disabled="!dirty || !!testing"
          @click="saveAll()"
        >
          保存
        </ElButton>
      </template>
    </header>
    <ElEmpty v-if="!modules.length" description="当前账号无权查看 AI 模型设置" :image-size="72" />
    <PageState
      v-else
      class="flex-none"
      :loading="firstLoading"
      :error="!ready && failed.length ? failed[0].state.errorMessage.value : ''"
      error-title="AI 模型设置加载失败"
      @retry="loadAll"
    >
      <div v-if="ready" class="flex-col gap-14px">
        <ElAlert
          v-for="item in failed"
          :key="item.key"
          type="error"
          show-icon
          :closable="false"
          :title="`${item.title}的设置没有读出来：${item.state.errorMessage.value}`"
        />
        <ServicePanel :state="state" />
        <KeyPanel :state="state" />
        <UsagePanel :modules="modules" />
        <p v-if="changes" class="text-12px text-secondary">{{ changes }}</p>
      </div>
    </PageState>
  </section>
</template>
