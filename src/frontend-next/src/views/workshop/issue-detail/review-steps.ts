import type { GuideStep } from '@/hooks/use-step-guide';
import { issueLineQuantityText } from '@/utils/materialIssueQuantities';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, inputBox, windowButton } from '@/components/guide/guide-targets';
import { blockedStep } from '@/components/guide/quantity-steps';
import { isDirectLine } from '../material-issues/materialIssueDisplay';
import { isTaskIssue, usesRoots } from './issue-lines';
import type { useIssueDetail } from './use-issue-detail';

export type IssueDetail = ReturnType<typeof useIssueDetail>;

export const reviewPhases = ['选领料单', '照单备料', '确认出库'];

const header = '[data-testid="material-issue-detail"]';
const approve = find(`${header} [data-testid="approve-issue"]`);
const sendBack = find(`${header} [data-testid="return-issue"]`);

/** 照单备料时一样一样对的清单 */
function pickList({ issue }: IssueDetail) {
  const current = issue.value!;
  const inRoots = usesRoots(current);
  if (current.assembly_tubes && isTaskIssue(current)) {
    const others = current.lines.filter(line => line.line_type === 'RAW');
    return [
      ...current.assembly_tubes.map(tube => `${tube.name} ${tube.color || ''}：${tube.requested_quantity} 支`),
      ...others.map(
        line => `${line.material_name}：${issueLineQuantityText(line.requested_quantity, line, inRoots, true)}`
      )
    ];
  }
  return current.lines.map(line => {
    const name = [line.material_name, line.color].filter(Boolean).join(' ');
    const amount = issueLineQuantityText(line.requested_quantity, line, inRoots, true);
    return `${name}：${amount}${isDirectLine(line) ? '（裁剪车间直接给，仓库不用拿）' : ''}`;
  });
}

function returnSteps({ returnReason }: IssueDetail): GuideStep[] {
  return [
    {
      key: 'reason',
      phase: 1,
      text: '写清楚为什么退，车间照着改。',
      tip: '比如“管材只有 200 支，先领 200”。写完点别的地方，再往下走。',
      target: inputBox('退回原因'),
      done: returnReason.value.trim().length >= 2,
      hold: 'choosing'
    },
    {
      key: 'send-back',
      phase: 1,
      text: '点「确认退回」。',
      tip: '退回后不会扣库存，车间改好会重新交上来。',
      target: () =>
        document
          .querySelector('textarea[aria-label="退回原因"]')
          ?.closest('.el-dialog')
          ?.querySelector('.el-dialog__footer .el-button--primary'),
      done: false
    }
  ];
}

function confirmStep({ previewError, previewReady }: IssueDetail): GuideStep {
  if (previewError.value || !previewReady.value) {
    return {
      key: 'recheck',
      phase: 2,
      text: '现在还不能出库。',
      tip: `${previewError.value} 点「重新核对」再看一次；还不行就点「取消」，把单子退回去改。`,
      done: false
    };
  }
  return {
    key: 'confirm',
    phase: 2,
    text: '料都交给领料人了，就点「确认出库」。',
    tip: '点了以后才扣库存。',
    target: windowButton('[data-testid="issue-live-preview"]'),
    done: false
  };
}

/** 仓库发料的每一步，全部由领料单当前的状态推出 */
export function reviewSteps(detail: IssueDetail, shortage: string, guide: GuideContext): GuideStep[] {
  const { issue, canReview, returnVisible, confirmVisible } = detail;
  if (!issue.value) return [];
  if (issue.value.status !== 'PENDING_REVIEW' || !canReview.value) {
    const reason = canReview.value ? '它已经发过料，或者已经退回去了。' : '你没有发料的权限，找管理员开通。';
    return [blockedStep('这张领料单不用再发料。', reason, guide.changeDoc)];
  }
  if (returnVisible.value) return returnSteps(detail);
  if (confirmVisible.value) return [confirmStep(detail)];
  if (shortage) {
    return [
      {
        key: 'shortage',
        phase: 1,
        text: '库存不够，这张单现在发不了。',
        tip: `${shortage}等货到了再发；要么点「退回修改」，让车间少领一点。`,
        target: sendBack,
        done: false,
        action: guide.changeDoc && { label: '换一张单', run: guide.changeDoc }
      }
    ];
  }
  return [
    {
      key: 'prepare',
      phase: 1,
      text: `照单子把料备齐，${issue.value.recipient?.name || '领料人'}来领。`,
      list: pickList(detail),
      tip: '数量不对就点「退回修改」，让车间改。',
      target: () => document.querySelector(`${header} .detail-table`),
      done: guide.settled.has('prepare'),
      action: { label: '都备齐了', run: () => guide.settle('prepare') }
    },
    {
      key: 'approve',
      phase: 2,
      text: '点「审核通过并出库」。',
      tip: '点了还会让你再看一遍，现在不扣库存。',
      target: approve,
      done: false
    }
  ];
}
