import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { adjustPendingWorkReport, fetchPendingWorkReportOrders, fetchWageScheme } from '@/api/workshopReporting';
import { useAssistantStore } from '@/store/modules/assistant';
import type { AssistantProposal, AssistantTurn } from '@/types/assistant';
import ReviewCard from './review-card.vue';

const refresh = vi.hoisted(() => vi.fn());
vi.mock('@/api/assistant');
vi.mock('@/api/workshopReporting');
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock('../use-record-refresh', () => ({ useRecordRefresh: () => refresh }));
const mocked = vi.mocked(api);
const record = { type: 'WAGE_SCHEME', id: 'w1', path: '/workshop/wage-schemes/w1' };

const card = (values: Partial<AssistantProposal> = {}): AssistantProposal => ({
  id: 'p1',
  label: '审核工价',
  impact: '',
  change_back: '',
  final: false,
  by_request: true,
  state: 'WAITING',
  can_undo: false,
  choices: [
    { key: 'RETURN', label: '退回', reason: true },
    { key: 'APPROVE', label: '批准', reason: false }
  ],
  picks: null,
  reason: '',
  outcome: '',
  reverses_id: null,
  expires_at: '2026-12-29T13:15:00Z',
  finished_at: null,
  items: [
    {
      number: 1,
      title: 'HT90001',
      changes: [{ name: '产品', before: '', after: '折叠椅' }],
      status: 'WAITING',
      error: '',
      record
    }
  ],
  ...values
});
const line = {
  id: 'l1',
  status: 'ACTIVE',
  operation_name: '焊接',
  display_name: '前脚管',
  display_label: '前脚管-铁-20*1.0',
  counting_mode_display: '按支计数',
  production_description: '',
  previous_price: '1.5000',
  note: '',
  declared_price: '1.8300',
  unit_price: '0.6100',
  times_per_product: 3,
  required_quantity: '500.0000'
};
const scheme = (values = {}) =>
  ({
    data: {
      id: 'w1',
      revision: 2,
      remark: '',
      scope_craft: { plan_category: 'METAL' },
      declared_total: '1.8300',
      estimated_total: '915.0000',
      lines: [line, { ...line, id: 'l2', status: 'INACTIVE', operation_name: '停用的' }],
      ...values
    },
    etag: 'e'
  }) as never;
const done = (outcome: string) => card({ state: 'DONE', outcome, finished_at: '2026-12-29T13:01:00Z' });

async function open(proposal = card()) {
  const store = useAssistantStore();
  store.conversationId = 'c1';
  store.turns = [
    { id: 't1', conversation_id: 'c1', picks: [], proposals: [proposal], tasks: [] } as unknown as AssistantTurn
  ];
  const wrapper = mount(
    {
      components: { ReviewCard },
      setup: () => ({ store }),
      template: '<ReviewCard v-for="card in store.turns[0].proposals" :key="card.id" :proposal="card" turn-id="t1" />'
    },
    { global: { plugins: [ElementPlus] } }
  );
  await flushPromises();
  const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
  const press = async (text: string) => {
    await button(text)!.trigger('click');
    await flushPromises();
  };
  return { wrapper, button, press };
}

describe('看过就办的卡', () => {
  beforeEach(() => {
    vi.useFakeTimers({ now: new Date('2026-12-29T13:00:00Z') });
    vi.resetAllMocks();
    setActivePinia(createPinia());
    vi.mocked(fetchWageScheme).mockResolvedValue(scheme());
  });
  afterEach(() => vi.useRealTimers());

  it('列出工序、计件方式和单价；批准带上看到的那一版，办完说接下来到谁', async () => {
    const { wrapper, press, button } = await open();
    expect(fetchWageScheme).toHaveBeenCalledExactlyOnceWith('w1');
    const text = wrapper.text();
    for (const words of ['焊接', '前脚管-铁-20*1.0', '按支计数', '以前 1.5', '0.61 × 3 次，共 500', '整单合计'])
      expect(text).toContain(words);
    expect(text).not.toContain('停用的');
    mocked.decideProposal.mockResolvedValue(done('已批准，接下来等总经理（秦示例）批准，批准后才生效。'));
    await press('批准');
    expect(mocked.decideProposal).toHaveBeenCalledExactlyOnceWith('p1', {
      decision: 'APPROVE',
      comment: '',
      seen: '2',
      finish: false
    });
    expect(refresh).toHaveBeenCalledExactlyOnceWith([{ ...record, title: 'HT90001' }]);
    expect(wrapper.text()).toContain('接下来等总经理（秦示例）批准');
    expect(wrapper.text()).not.toContain('焊接');
    expect(button('批准')).toBeUndefined();
  });

  it('明细没取到就没有批准和退回，重试以后才有', async () => {
    vi.mocked(fetchWageScheme).mockRejectedValueOnce(new Error('x'));
    const { wrapper, button, press } = await open();
    expect(wrapper.get('[role="alert"]').text()).toContain('明细没有取到。');
    expect(button('批准')).toBeUndefined();
    expect(button('退回')).toBeUndefined();
    await press('重试');
    expect(button('批准')).toBeDefined();
  });

  it('退回要写原因；他说过的先放在框里', async () => {
    const { wrapper, button, press } = await open();
    await press('退回');
    expect(button('批准')).toBeUndefined();
    expect(button('退回')!.attributes('disabled')).toBeDefined();
    await wrapper.get('textarea').setValue(' 贵 ');
    expect(button('退回')!.attributes('disabled')).toBeDefined();
    await wrapper.get('textarea').setValue(' 焊接定高了 ');
    mocked.decideProposal.mockResolvedValue(done('已退回，车间会收到通知。'));
    await press('退回');
    expect(mocked.decideProposal).toHaveBeenCalledWith('p1', {
      decision: 'RETURN',
      comment: '焊接定高了',
      seen: '2',
      finish: false
    });
    wrapper.unmount();
    const said = await open(card({ reason: '焊接定高了' }));
    expect(said.wrapper.get<HTMLTextAreaElement>('textarea').element.value).toBe('焊接定高了');
    expect(mocked.decideProposal).toHaveBeenCalledOnce();
  });

  it('刚被改过：原因写在卡上，换成新的那一版再看', async () => {
    const { wrapper, press } = await open();
    mocked.decideProposal.mockRejectedValueOnce(
      Object.assign(new Error('x'), {
        isAxiosError: true,
        response: { status: 409, data: { error: { message: '这份工价刚改过，请看过新的再办。' } } }
      })
    );
    mocked.pollTurn.mockRejectedValue(new Error('x'));
    vi.mocked(fetchWageScheme).mockResolvedValue(scheme({ revision: 4 }));
    await press('批准');
    expect(wrapper.get('[role="alert"]').text()).toBe('这份工价刚改过，请看过新的再办。');
    mocked.decideProposal.mockResolvedValue(done('已批准，2026-12-29 起生效。'));
    await press('批准');
    expect(mocked.decideProposal).toHaveBeenLastCalledWith('p1', expect.objectContaining({ seen: '4' }));
  });

  it('过了 15 分钟不能批，重新打开；办完的不再去取单价', async () => {
    const { wrapper, button, press } = await open();
    vi.advanceTimersByTime(15 * 60_000 + 5000);
    await flushPromises();
    expect(button('批准')).toBeUndefined();
    mocked.pressProposal.mockResolvedValue(card({ expires_at: '2026-12-29T13:31:00Z' }));
    await press('重新打开');
    expect(button('批准')).toBeDefined();
    expect(fetchWageScheme).toHaveBeenCalledTimes(2);
    wrapper.unmount();
    vi.mocked(fetchWageScheme).mockClear();
    await open(done('已批准，2026-12-29 起生效。'));
    expect(fetchWageScheme).not.toHaveBeenCalled();
  });

  describe('核实打卡报工', () => {
    const punch = { type: 'PUNCH_REPORT', id: 't8', path: '/workshop/work-reports', date: '2026-12-29' };
    const row = (id: string, employee: string, quantity: number) => ({
      id,
      employee_id: employee,
      employee_name: employee,
      operation_name: '切管',
      display_name: '前脚管',
      production_line: null,
      quantity,
      unit: '支'
    });
    const orders = (etag: string, ...rows: object[]) =>
      ({ data: [{ task_id: 'other' }, { task_id: 't8', etag, rows }], meta: { total: 2 } }) as never;
    const punchCard = () => {
      const made = card({ label: '核实打卡报工', choices: [{ key: 'CONFIRM', label: '整单提交', reason: false }] });
      made.items = [{ ...made.items[0]!, title: 'HT90008 12-29', record: punch }];
      return made;
    };
    beforeEach(() => {
      vi.mocked(fetchPendingWorkReportOrders).mockResolvedValue(
        orders('"v1"', row('1', '工人甲', 60), row('2', '工人乙', 45), row('3', '工人甲', 20))
      );
    });

    it('按人列出报了多少，整单提交带上看到的那一版', async () => {
      const { wrapper, press } = await open(punchCard());
      expect(fetchPendingWorkReportOrders).toHaveBeenCalledExactlyOnceWith(1, 100, '2026-12-29');
      expect(wrapper.findAll('[aria-label="打卡报工明细"] li').map(item => item.text())).toEqual([
        '工人甲切管 · 前脚管60 支切管 · 前脚管20 支',
        '工人乙切管 · 前脚管45 支'
      ]);
      mocked.decideProposal.mockResolvedValue(done('3 条都算进报工记录了。'));
      await press('整单提交');
      expect(mocked.decideProposal).toHaveBeenCalledExactlyOnceWith('p1', {
        decision: 'CONFIRM',
        comment: '',
        seen: '"v1"',
        finish: false
      });
    });

    it('数不对的在卡上改；没改完不能提交，改完带上新的一版', async () => {
      const fixable = (etag: string, quantity: number, reported: number | null) =>
        ({
          data: [
            {
              task_id: 't8',
              etag,
              can_confirm: true,
              rows: [
                {
                  ...row('2', '工人乙', quantity),
                  etag: '"r"',
                  reported_quantity: reported,
                  adjusted_by_name: '陈示例'
                }
              ]
            }
          ],
          meta: { total: 1 }
        }) as never;
      vi.mocked(fetchPendingWorkReportOrders)
        .mockResolvedValueOnce(fixable('"v1"', 45, null))
        .mockResolvedValue(fixable('"v2"', 40, 45));
      vi.mocked(adjustPendingWorkReport).mockResolvedValue({ notice: '' } as never);
      const { wrapper, press, button } = await open(punchCard());
      await press('改');
      expect(button('整单提交')!.attributes('disabled')).toBeDefined();
      await wrapper.get('[aria-label="打卡报工明细"] input').setValue('40');
      await press('保存');
      await flushPromises();
      expect(adjustPendingWorkReport).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ id: '2' }), 40);
      expect(wrapper.get('[aria-label="打卡报工明细"]').text()).toContain('40 支');
      expect(wrapper.get('[aria-label="打卡报工明细"]').text()).toContain('原报 45，陈示例改');
      mocked.decideProposal.mockResolvedValue(done('1 条都算进报工记录了。'));
      await press('整单提交');
      expect(mocked.decideProposal).toHaveBeenCalledExactlyOnceWith('p1', expect.objectContaining({ seen: '"v2"' }));
    });

    it('报完就完工的再问一句；不同意就不交', async () => {
      const asks = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
      const finishing = Object.assign(new Error('x'), {
        response: { status: 400, data: { error: { field_errors: { confirm_plan_completion: ['x'] } } } }
      });
      mocked.decideProposal.mockRejectedValueOnce(finishing).mockRejectedValueOnce(finishing);
      const { press, button } = await open(punchCard());
      await press('整单提交');
      expect(mocked.decideProposal).toHaveBeenCalledOnce();
      expect(refresh).not.toHaveBeenCalled();
      expect(button('整单提交')).toBeDefined();
      asks.mockResolvedValueOnce('confirm' as never);
      mocked.decideProposal.mockResolvedValueOnce(done('3 条都算进报工记录了。'));
      await press('整单提交');
      expect(mocked.decideProposal).toHaveBeenLastCalledWith('p1', expect.objectContaining({ finish: true }));
      expect(refresh).toHaveBeenCalledOnce();
    });

    it('已经被别人核完了：说清楚，没有按钮', async () => {
      vi.mocked(fetchPendingWorkReportOrders).mockResolvedValue({ data: [], meta: { total: 0 } } as never);
      const { wrapper, button } = await open(punchCard());
      expect(wrapper.get('[role="alert"]').text()).toContain('这张单这一天没有等着核实的了。');
      expect(button('整单提交')).toBeUndefined();
    });
  });
});
