<script setup lang="ts">
import { computed, ref } from 'vue';
import { ElMessageBox } from 'element-plus';
import { modelClients } from '@/api/ai-models';
import type { AiModule } from '@/api/ai-models';
import { useAuthStore } from '@/stores/auth';
import ModuleSection from './modules/module-section.vue';

const auth = useAuthStore();
/** 每一块由各自的权限决定看不看得到，互相看不到对方的 Key */
const modules = computed(() => {
  const all: Array<{ key: AiModule; title: string; canView: boolean; canEdit: boolean }> = [
    {
      key: 'outreach',
      title: '获客',
      canView: auth.hasPermission('ai_gateway.view_aisettings'),
      canEdit: auth.hasPermission('ai_gateway.change_aisettings')
    },
    {
      key: 'assistant',
      title: '企业智能体',
      canView: auth.hasPermission('assistant.manage_assistant'),
      canEdit: auth.hasPermission('assistant.manage_assistant')
    }
  ];
  return all.filter(item => item.canView);
});

const sections = ref<Array<InstanceType<typeof ModuleSection>>>([]);

/** 在系统配置的窗口里打开时，关窗口前先问 */
async function canClose() {
  if (!sections.value.some(section => section?.hasChanges())) return true;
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
  <section class="h-full flex-col gap-24px overflow-auto" aria-label="AI 模型">
    <h1 class="text-20px font-600 leading-28px">AI 模型</h1>
    <ElEmpty v-if="!modules.length" description="当前账号无权查看 AI 模型设置" :image-size="72" />
    <!-- 每块按内容撑开，不收缩：里面的加载容器是按整页写的，直接放会叠在一起 -->
    <div v-for="item in modules" :key="item.key" class="min-h-160px flex-none">
      <ModuleSection ref="sections" :title="item.title" :client="modelClients[item.key]" :can-edit="item.canEdit" />
    </div>
  </section>
</template>
