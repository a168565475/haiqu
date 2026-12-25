import { reactive } from 'vue';
import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as assistantApi from '@/api/assistant';
import * as groupsApi from '@/api/purchaseGroups';
import * as ordersApi from '@/api/purchaseOrders';
import type { AssistantDraftContent } from '@/types/assistant';
import { groupFixture, mountForm, nextButton, options } from './spec-support';

const state = vi.hoisted(() => ({ route: {} as Record<string, any>, push: vi.fn() }));
vi.mock('vue-router', () => ({
  useRoute: () => state.route,
  onBeforeRouteLeave: vi.fn(),
  onBeforeRouteUpdate: vi.fn(),
  useRouter: () => ({ push: state.push, replace: vi.fn() })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    initialized: true,
    identityReady: true,
    user: { id: 1, is_superuser: false },
    hasPermission: () => true,
    moduleCan: () => true
  })
}));
vi.mock('@/api/assistant');
vi.mock('@/api/purchaseGroups');
vi.mock('@/api/purchaseOrders');

const draft = (values: Partial<AssistantDraftContent> = {}): AssistantDraftContent => ({
  id: 'd1',
  form: 'PURCHASE',
  task_number: 'SC-1',
  group_id: 'group-1',
  bom_ids: [],
  path: '/purchase-groups/group-1/batches/new?assistant_draft=d1',
  lines: [{ key: 'group-line-1', name: '材料1', unit: '个', quantity: '30', delivery_date: '2099-12-30' }],
  skipped: [{ material: '纸箱', why: '这张单上没有找到这种料' }],
  notes: [],
  problem: '',
  ...values
});

let wrapper: VueWrapper | undefined;
async function open(query: Record<string, string>, group = groupFixture()) {
  vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' });
  state.route = reactive({
    name: 'purchase-batch-create',
    fullPath: `/purchase-groups/group-1/batches/new?${new URLSearchParams(query)}`,
    params: { groupId: 'group-1' },
    query
  });
  const mounted = await mountForm();
  wrapper = mounted.wrapper;
  await flushPromises();
  return mounted.page as any;
}
const notice = () => wrapper!.find('[data-testid="assistant-draft-notice"]');

beforeEach(() => {
  localStorage.clear();
  vi.resetAllMocks();
  setActivePinia(createPinia());
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe = vi.fn();
      unobserve = vi.fn();
      disconnect = vi.fn();
    }
  );
  vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue(options() as never);
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
  vi.unstubAllGlobals();
});

describe('智能体备好的采购内容', () => {
  it('没有草稿编号时不去取，也不显示提示', async () => {
    const page = await open({});
    expect(assistantApi.fetchDraft).not.toHaveBeenCalled();
    expect(notice().exists()).toBe(false);
    expect(page.lines[0].delivery_date).toBe('');
    expect(wrapper!.find('.is-assistant-filled').exists()).toBe(false);
  });

  it('只填数量和交期，标出来并提醒；单价、供应商就算混进来也不填', async () => {
    const line = { ...draft().lines[0], unit_price: '0.01', supplier_id: 'supplier-1' };
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft({ lines: [line] }));
    const page = await open({ assistant_draft: 'd1' });
    expect(page.lines[0]).toMatchObject({
      actual_purchase_quantity: '30',
      delivery_date: '2099-12-30',
      unit_price: '',
      supplier_id: null
    });
    expect(page.lines[1].delivery_date).toBe('');
    expect(notice().text()).toContain('请逐项核对');
    expect(notice().text()).toContain('没填 纸箱：这张单上没有找到这种料');
    // 品名、数量、交期三格有底色；他一改，那一格就没有了
    expect(wrapper!.findAll('td.is-assistant-filled')).toHaveLength(3);
    page.editLine(page.lines[0], { actual_purchase_quantity: '25' });
    await flushPromises();
    expect(wrapper!.findAll('td.is-assistant-filled')).toHaveLength(2);
    expect(groupsApi.confirmPurchaseBatchPage).not.toHaveBeenCalled();
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
  });

  it('他以前填过的格子不动', async () => {
    const page = await open({ batch_session_id: '11111111-1111-1111-1111-111111111111' });
    page.editLine(page.lines[0], { actual_purchase_quantity: '7', delivery_date: '2099-01-02' });
    await flushPromises();
    wrapper!.unmount();
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft());
    const again = await open({ batch_session_id: '11111111-1111-1111-1111-111111111111', assistant_draft: 'd1' });
    expect(again.lines[0]).toMatchObject({ actual_purchase_quantity: '7', delivery_date: '2099-01-02' });
    expect(wrapper!.findAll('td.is-assistant-filled')).toHaveLength(1);
  });

  it('关掉再打开，本机存着的仍是智能体填的值，照样有底色', async () => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft());
    const query = { batch_session_id: '11111111-1111-1111-1111-111111111111', assistant_draft: 'd1' };
    await open(query);
    wrapper!.unmount();
    const again = await open(query);
    expect(again.lines[0]).toMatchObject({ actual_purchase_quantity: '30', delivery_date: '2099-12-30' });
    expect(wrapper!.findAll('td.is-assistant-filled')).toHaveLength(3);
  });

  it('分区多时替他选好料所在的分区', async () => {
    const group = groupFixture();
    group.progress.lines[1].source_snapshot.section_title_snapshot = '五金件';
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft());
    const page = await open({ assistant_draft: 'd1' }, group);
    expect(page.selectedSections).toEqual(['辅料']);
    expect(page.sectionPickerOpen).toBe(false);
  });

  it.each([
    ['过期', draft({ lines: [], problem: '这份草稿过了 30 分钟，没有填。' }), '30 分钟'],
    ['在别的采购需求里', draft({ group_id: 'group-2' }), '不在这张采购需求里']
  ])('%s时不填，说明原因', async (_, content, text) => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(content);
    const page = await open({ assistant_draft: 'd1' });
    expect(notice().text()).toContain(text);
    expect(page.lines[0].delivery_date).toBe('');
  });

  it('取草稿出错时页面照常能用', async () => {
    vi.mocked(assistantApi.fetchDraft).mockRejectedValue(new Error('x'));
    const page = await open({ assistant_draft: 'd1' });
    expect(notice().text()).toContain('没有替你填');
    expect(page.lines).toHaveLength(2);
    expect(nextButton(wrapper!).attributes('disabled')).toBeUndefined();
  });

  it('保存出新批次后报一声；没有草稿时不报', async () => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft());
    vi.mocked(assistantApi.reportDraftSaved).mockResolvedValue({} as never);
    const page = await open({ assistant_draft: 'd1' });
    expect(assistantApi.reportDraftSaved).not.toHaveBeenCalled();
    page.group = { ...page.group, batches: [{ batch_number: 1, status: 'SUBMITTED' }] };
    await flushPromises();
    expect(assistantApi.reportDraftSaved).toHaveBeenCalledWith('d1');
  });
});
