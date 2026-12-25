import { computed, reactive, ref } from 'vue';
import { useRoute } from 'vue-router';
import { fetchDraft, reportDraftSaved } from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import type { AssistantDraftContent } from '@/types/assistant';

/**
 * 填写页地址里带着草稿编号时，取回智能体备好的内容。没带编号时什么都不做，页面和原来一样。
 * 填进哪几格由页面决定，只填没动过的；保存仍走页面自己的按钮。
 */
export function useAssistantDraft() {
  const route = useRoute();
  const id = computed(() => String(route.query?.assistant_draft || ''));
  const content = ref<AssistantDraftContent | null>(null);
  /** 提示条第一句；空就不显示提示条 */
  const headline = ref('');
  /** 整份没填的原因 */
  const problem = ref('');
  /** 应该去别的页面填时的地址 */
  const elsewhere = ref('');
  /** 填过的格子和填进去的值，键为“行:格” */
  const filled = reactive(new Map<string, string>());

  function reset() {
    content.value = null;
    headline.value = '';
    problem.value = '';
    elsewhere.value = '';
    filled.clear();
  }

  /** 取不到、过期、没权限都返回空，原因写在提示条里 */
  async function load(): Promise<AssistantDraftContent | null> {
    reset();
    const current = id.value;
    if (!current) return null;
    try {
      const result = await fetchDraft(current);
      if (current !== id.value) return null;
      content.value = result;
      problem.value = result.problem;
      return result.problem ? null : result;
    } catch (error) {
      if (current === id.value) {
        problem.value = apiErrorMessage(error, { fallback: '没有取到智能体备好的内容，这一页没有替你填。' });
      }
      return null;
    }
  }

  function mark(row: string, field: string, value: string) {
    filled.set(`${row}:${field}`, value);
  }

  /** 还是智能体填的那个值；他改过就不算了 */
  function isFilled(row: string, field: string, value: () => string) {
    const key = `${row}:${field}`;
    return filled.size > 0 && filled.has(key) && filled.get(key) === value();
  }

  /** 保存成功后告诉智能体，下一问它才知道；没报成不影响单据 */
  async function reportSaved() {
    if (!id.value) return;
    try {
      useAssistantStore().updateDraft(await reportDraftSaved(id.value));
    } catch {
      // 单据已经保存，这里只是让智能体知道
    }
  }

  return { id, content, headline, problem, elsewhere, filled, load, mark, isFilled, reportSaved };
}

export type AssistantDraftState = ReturnType<typeof useAssistantDraft>;
