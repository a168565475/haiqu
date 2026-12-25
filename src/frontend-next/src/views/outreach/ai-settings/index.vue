<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchAiSettings, outreachErrorMessage, updateAiSettings } from '@/api/outreach';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { useAuthStore } from '@/stores/auth';
import type { AiSettingsPage, Versioned } from '@/types/outreach';

/** 获客专用的两项。型号和 Key 在「系统配置 → AI 模型」 */
const auth = useAuthStore();
const canView = computed(() => auth.hasPermission('ai_gateway.view_aisettings'));
const canEdit = computed(() => auth.hasPermission('ai_gateway.change_aisettings'));
const loading = ref(false);
const saving = ref(false);
const errorMessage = ref('');
const settings = ref<AiSettingsPage['settings'] | null>(null);
const etag = ref<string | null>(null);
const form = reactive({ classify_replies: false, grading_rules: '' });

const defaultRules = computed(() => settings.value?.default_grading_rules ?? '');
const rulesChanged = computed(() => Boolean(settings.value) && form.grading_rules.trim() !== defaultRules.value.trim());
/** 和默认标准一样时存空，以后默认标准更新了能跟着变 */
const payload = () => ({
  classify_replies: form.classify_replies,
  grading_rules: rulesChanged.value ? form.grading_rules.trim() : ''
});
const dirty = computed(
  () =>
    Boolean(settings.value) &&
    (payload().classify_replies !== settings.value!.classify_replies ||
      payload().grading_rules !== settings.value!.grading_rules)
);
useUnsavedChanges(() => canEdit.value && dirty.value);

function apply(result: Versioned<AiSettingsPage>) {
  settings.value = result.data.settings;
  etag.value = result.etag;
  form.classify_replies = result.data.settings.classify_replies;
  form.grading_rules = result.data.settings.grading_rules || result.data.settings.default_grading_rules;
}

async function load() {
  loading.value = true;
  errorMessage.value = '';
  try {
    apply(await fetchAiSettings());
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error);
  } finally {
    loading.value = false;
  }
}

async function save() {
  if (!etag.value) return;
  saving.value = true;
  try {
    apply(await updateAiSettings(payload(), etag.value));
    ElMessage.success('已保存，立即生效');
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error));
  } finally {
    saving.value = false;
  }
}

onMounted(() => {
  if (canView.value) load();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看回信和分级设置" :image-size="72" />
  <PageState v-else :loading="loading" :error="errorMessage" error-title="回信和分级设置加载失败" @retry="load">
    <section class="h-full flex-col gap-12px overflow-auto" aria-label="回信和分级">
      <h1 class="text-20px font-600 leading-28px">回信和分级</h1>
      <PagePanel v-if="settings" title="设置">
        <template v-if="canEdit" #actions>
          <ElButton type="primary" data-testid="save-rules" :loading="saving" @click="save">保存</ElButton>
        </template>
        <ElForm label-position="top" class="max-w-760px" :disabled="!canEdit" @submit.prevent>
          <ElFormItem label="AI 读客户回信">
            <ElSwitch v-model="form.classify_replies" aria-label="AI 读客户回信" />
          </ElFormItem>
          <ElFormItem>
            <template #label>
              <span class="inline-flex items-center gap-12px">
                分级标准
                <ElButton v-if="canEdit && rulesChanged" link type="primary" @click="form.grading_rules = defaultRules">
                  恢复默认
                </ElButton>
              </span>
            </template>
            <ElInput v-model="form.grading_rules" type="textarea" :rows="12" maxlength="4000" aria-label="分级标准" />
          </ElFormItem>
        </ElForm>
      </PagePanel>
    </section>
  </PageState>
</template>
