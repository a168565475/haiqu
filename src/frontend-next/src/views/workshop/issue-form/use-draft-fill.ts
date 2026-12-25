import { computed } from 'vue';
import type { Ref } from 'vue';
import { useAssistantDraft } from '@/components/assistant/use-assistant-draft';
import type { IssueContext } from './use-issue-context';
import type { InitialPicker } from './use-issue-loading';

/** 把智能体备好的料和数量填进领料页。领料人、时间不填 */
export function useDraftFill(context: IssueContext, partitions: Ref<InitialPicker | null>) {
  const { requirements, selected } = context;
  const assistantDraft = useAssistantDraft();
  const { headline, mark } = assistantDraft;
  const openPicker = () => partitions.value?.openInitialRawPicker();

  async function fill() {
    const content = await assistantDraft.load();
    if (!content?.lines.length) {
      if (content) headline.value = '智能体打开了这张单，料要你自己选。';
      openPicker();
      return;
    }
    // 取草稿的时候他可能已经选了料，选过的不碰
    const lines = content.lines.filter(
      line => !(line.key in selected) && requirements.value.some(row => row.requirement_id === line.key)
    );
    lines.forEach(line => {
      selected[line.key] = line.quantity ?? '';
      mark(line.key, 'quantity', line.quantity ?? '');
    });
    headline.value = lines.length
      ? `智能体替你选了 ${lines.length} 种料，有底色的数量是它填的。请逐项核对，选好领料人，再自己提交。`
      : '智能体没有替你填内容。';
  }

  /** 页面读完资料会打开选料窗口；带着草稿时改成先填，没有可填的才打开窗口 */
  const pickerOrDraft = computed<InitialPicker | null>(() =>
    partitions.value && assistantDraft.id.value ? { openInitialRawPicker: fill } : partitions.value
  );

  /** 智能体填的数量，键为需求行编号；改过的由明细表自己比出来 */
  const assistantQuantities = computed(() =>
    Object.fromEntries([...assistantDraft.filled].map(([key, value]) => [key.slice(0, key.lastIndexOf(':')), value]))
  );

  return { assistantDraft, pickerOrDraft, assistantQuantities };
}
