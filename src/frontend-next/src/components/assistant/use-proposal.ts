import { computed, onBeforeUnmount, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import type { AssistantProposal, AssistantProposalState } from '@/types/assistant';
import { useReport } from './use-report';

interface ProposalCard {
  proposal: AssistantProposal;
  turnId: string;
}

/** 确认卡和审核卡共用：到点算过期，一次只办一件，“备得不对” */
export function useProposal(props: Readonly<ProposalCard>) {
  const assistant = useAssistantStore();
  const openReport = useReport();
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

  /** 整问已经标过“答得不对”的，卡上不再给一个 */
  const canReport = computed(() => !assistant.turns.find(turn => turn.id === props.turnId)?.reported);
  const report = () =>
    openReport(
      { id: props.turnId, reported: false },
      `${props.proposal.label} ${props.proposal.items[0]?.title ?? ''}`
    );

  return { state, working, run, canReport, report };
}
