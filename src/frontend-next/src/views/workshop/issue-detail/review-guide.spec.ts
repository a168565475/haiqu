import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElNotification } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { bubble, guideAction, guideList, page, sayGuide } from '@/test/guide';
import { detail } from '../issue-form/spec-fixtures';
import IssueDetail from './index.vue';

const api = vi.hoisted(() => ({
  detail: vi.fn(),
  preview: vi.fn(),
  confirm: vi.fn(),
  returned: vi.fn(),
  list: vi.fn()
}));
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { issueId: 'issue-1' }, query: {} }),
  useRouter: () => ({ push: vi.fn() })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { id: 1, is_superuser: true }, hasPermission: () => true })
}));
vi.mock('@/api/materialIssues', () => ({
  materialIssueProductImageUrl: () => '',
  fetchMaterialIssue: api.detail,
  fetchMaterialIssues: api.list,
  previewMaterialIssue: api.preview,
  confirmMaterialIssue: api.confirm,
  returnMaterialIssue: api.returned
}));

const pending = () => ({ ...detail(), status: 'PENDING_REVIEW' });
let wrapper: VueWrapper;
async function open(issue: object) {
  window.history.replaceState({ guide: true }, '');
  api.detail.mockResolvedValue({ data: issue, etag: '"1"' });
  wrapper = mount(IssueDetail, {
    attachTo: document.body,
    global: { plugins: [ElementPlus], stubs: { ProductImage: true } }
  });
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
}
const notify = () => vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(ElMessage, 'success').mockReturnValue({ close: vi.fn() });
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  window.history.replaceState(null, '');
});

describe('教我发料', () => {
  it('照单子备料，再审核，最后确认出库才扣库存', async () => {
    const said = notify();
    await open(pending());
    expect(bubble().text()).toContain('照单子把料备齐，领料人来领');
    expect(guideList()).toEqual(['前脚管 黑色：5 支']);
    await guideAction('都备齐了');
    await sayGuide('点「审核通过并出库」');
    api.preview.mockResolvedValue({ can_confirm: true, lines: [{ line_id: 'line-1' }] });
    await page.get('[data-testid="approve-issue"]').trigger('click');
    await sayGuide('料都交给领料人了，就点「确认出库」');
    expect(api.confirm).not.toHaveBeenCalled();
    api.confirm.mockResolvedValue({ data: { ...pending(), status: 'ISSUED' }, etag: '"2"' });
    await page
      .findAll('button')
      .find(button => button.text() === '确认出库')!
      .trigger('click');
    await flushPromises();
    expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '发料办好了' }));
    expect(bubble().exists()).toBe(false);
  });

  it('库存不够时说清差多少，带着写原因退回去', async () => {
    const said = notify();
    const issue = pending();
    await open({ ...issue, lines: [{ ...issue.lines[0], requested_quantity: '500', max_issue_quantity: '70' }] });
    expect(bubble().text()).toContain('库存不够，这张单现在发不了');
    expect(bubble().text()).toContain('可领 70 支');
    await page.get('[data-testid="return-issue"]').trigger('click');
    await sayGuide('写清楚为什么退');
    const reason = page.get<HTMLTextAreaElement>('textarea[aria-label="退回原因"]');
    reason.element.focus();
    await reason.setValue('先领 70 支');
    reason.element.blur();
    await sayGuide('点「确认退回」');
    api.returned.mockResolvedValue({ data: { ...issue, status: 'RETURNED' }, etag: '"2"' });
    await page
      .findAll('button')
      .find(button => button.text() === '确认退回')!
      .trigger('click');
    await flushPromises();
    expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '已经退回车间' }));
  });

  it('已经发过的不再教，可以换一张单', async () => {
    api.list.mockResolvedValue({ data: [], meta: { total: 0 } });
    await open({ ...detail(), status: 'ISSUED' });
    expect(bubble().text()).toContain('这张领料单不用再发料');
    await guideAction('换一张单');
    await vi.waitFor(() => expect(page.find('[data-testid="guide-task-picker"]').exists()).toBe(true));
  });
});
