import { computed, onBeforeUnmount, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import type { AssistantProposal, AssistantProposalState } from '@/types/assistant';

interface ProposalCard {
  proposal: AssistantProposal;
  turnId: string;
}

/** 确认卡和审核卡共用：到点算过期，一次只办一件 */
export function useProposal(props: Readonly<ProposalCard>) {
  const assistant = useAssistantStore();
  const now = ref(Date.now());
  const timer = setInterval(() => (now.value = Date.now()), 5000);
  onBeforeUnmount(() => clearInterval(timer));

  /** 开着页面放久了，到点就按过期显示；真正的判断在服务器 */
  const state = computed<AssistantProposalState>(() => {
    const { state: saved, expires_at: end } = props.proposal;
    return ['WAITING', 'PRICING'].includes(saved) && Date.parse(end) <= now.value ? 'EXPIRED' : saved;
  });
  const working = ref('');

  /** 出错时以服务器为准：可能在别的窗口办过了，或已经过期 */
  async function run(action: string, work: () => Promise<void>, failed: (text: string) => void = ElMessage.error) {
    if (working.value) return;
    working.value = action;
    try {
      await work();
    } catch (error) {
      failed(apiErrorMessage(error, { fallback: '没有成功，请再试一次。' }));
      await assistant.reloadTurn(props.turnId);
    } finally {
      working.value = '';
    }
  }

  return { state, working, run };
}
