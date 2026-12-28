import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import type { AssistantProposal, AssistantTurn } from '@/types/assistant';
import ProposalCard from './proposal-card.vue';

const refresh = vi.hoisted(() => vi.fn());
vi.mock('@/api/assistant');
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock('../use-record-refresh', () => ({ useRecordRefresh: () => refresh }));
const mocked = vi.mocked(api);

const card = (values: Partial<AssistantProposal> = {}): AssistantProposal => ({
  id: 'p1',
  label: '暂停生产任务',
  impact: '暂停期间不能领料。',
  change_back: '可以撤回。',
  final: false,
  by_request: true,
  state: 'WAITING',
  can_undo: false,
  reverses_id: null,
  expires_at: '2026-12-24T13:15:00Z',
  finished_at: null,
  items: [
    {
      number: 1,
      title: 'HT90001',
      changes: [
        { name: '状态', before: '生产中', after: '已暂停' },
        { name: '原因', before: '', after: '等客户确认颜色' }
      ],
      status: 'WAITING',
      error: '',
      record: { type: 'PRODUCTION_TASK', id: 'a1', path: '/production-tasks/a1' },
      prices: null
    }
  ],
  ...values
});
const done = card({ state: 'DONE', can_undo: true, finished_at: '2026-12-24T13:01:00Z' });
done.items = [{ ...done.items[0], status: 'DONE' }];

function open(proposal: AssistantProposal) {
  const store = useAssistantStore();
  store.conversationId = 'c1';
  store.turns = [
    { id: 't1', conversation_id: 'c1', picks: [], proposals: [proposal], tasks: [] } as unknown as AssistantTurn
  ];
  const wrapper = mount(
    {
      components: { ProposalCard },
      setup: () => ({ store }),
      template: '<ProposalCard v-for="card in store.turns[0].proposals" :key="card.id" :proposal="card" turn-id="t1" />'
    },
    { global: { plugins: [ElementPlus] } }
  );
  const press = async (text: string) => {
    await wrapper
      .findAll('button')
      .find(button => button.text() === text)!
      .trigger('click');
    await flushPromises();
  };
  const buttons = () => wrapper.findAll('footer button').map(button => button.text());
  return { wrapper, press, buttons, store };
}

describe('确认卡', () => {
  beforeEach(() => {
    vi.useFakeTimers({ now: new Date('2026-12-24T13:00:00Z') });
    vi.resetAllMocks();
    setActivePinia(createPinia());
  });
  afterEach(() => vi.useRealTimers());

  it('写清改什么和影响，点确认只带卡的编号，执行后刷新开着的页面', async () => {
    const { wrapper, press, buttons } = open(card());
    expect(wrapper.text()).toContain('生产中 → 已暂停');
    expect(wrapper.text()).toContain('等客户确认颜色');
    expect(wrapper.text()).toContain('暂停期间不能领料。');
    mocked.pressProposal.mockResolvedValue(done);
    await press('确认');
    expect(mocked.pressProposal).toHaveBeenCalledExactlyOnceWith('p1', 'confirm', undefined);
    expect(refresh).toHaveBeenCalledWith([
      { type: 'PRODUCTION_TASK', id: 'a1', path: '/production-tasks/a1', title: 'HT90001' }
    ]);
    expect(wrapper.text()).toContain('已执行');
    expect(buttons()).toEqual(['撤回']);
  });

  it('没有执行成时写明原因，可以重新准备，不刷新页面', async () => {
    const { wrapper, press, buttons } = open(card());
    const failed = card({ state: 'FAILED' });
    failed.items = [{ ...failed.items[0], status: 'FAILED', error: '业务资料已有更新，请重新预览。' }];
    mocked.pressProposal.mockResolvedValue(failed);
    await press('确认');
    expect(wrapper.get('[role="alert"]').text()).toContain('业务资料已有更新');
    expect(refresh).toHaveBeenCalledWith([]);
    expect(buttons()).toEqual(['重新准备']);
  });

  it('新建的执行前没有链接，改不回来的话要醒目', () => {
    const assign = card({ label: '派工作', change_back: '验收通过后不能改回。', final: true });
    assign.items = [{ ...assign.items[0], title: '盘点 B 区', record: { type: 'FACTORY_WORK', id: '', path: '' } }];
    const { wrapper } = open(assign);
    expect(wrapper.text()).toContain('盘点 B 区');
    expect(wrapper.find('.el-button.is-link').exists()).toBe(false);
    expect(wrapper.get('.text-danger').text()).toBe('验收通过后不能改回。');
  });

  it('建排产有几个产品就列几行，执行后标题去排产单', async () => {
    const plan = card({ label: '建排产' });
    plan.items = [
      {
        ...plan.items[0],
        changes: ['休闲桌：200张', '休闲椅：800把'].map(after => ({ name: '产品', before: '', after }))
      }
    ];
    const { wrapper, press } = open(plan);
    expect(wrapper.findAll('dd').map(row => row.text())).toEqual(['休闲桌：200张', '休闲椅：800把']);
    const made = { ...plan.items[0], status: 'DONE' as const };
    made.record = { ...made.record, path: '/workshop/scheduling/s1' };
    mocked.pressProposal.mockResolvedValue({ ...plan, state: 'DONE', items: [made] });
    await press('确认');
    expect(refresh).toHaveBeenCalledWith([expect.objectContaining({ type: 'PRODUCTION_TASK', id: 'a1' })]);
  });

  describe('一次办几条', () => {
    const several = (values: Partial<AssistantProposal> = {}) => {
      const made = card(values);
      const [one] = made.items;
      made.items = [
        one,
        { ...one, number: 2, title: 'HT90003-1', record: { ...one.record, id: 'a2' } },
        { ...one, number: 3, title: 'HT90005', changes: [], status: 'FAILED', error: '只有生产中的任务可以暂停。' }
      ];
      return made;
    };
    const ticks = (wrapper: ReturnType<typeof open>['wrapper']) =>
      wrapper.findAll<HTMLInputElement>('input[type="checkbox"]').map(box => box.element.checked);

    it('默认全选，办不了的不能勾；共同的内容只写一次；只把勾了的序号交上去', async () => {
      const { wrapper, press, buttons } = open(several());
      expect(ticks(wrapper)).toEqual([true, true, true]);
      expect(wrapper.text().match(/等客户确认颜色/g)).toHaveLength(1);
      expect(wrapper.text()).toContain('办不了');
      expect(wrapper.text()).toContain('只有生产中的任务可以暂停。');
      expect(buttons()).toEqual(['确认（2 项）', '取消']);
      await wrapper.findAll('input[type="checkbox"]')[1].setValue(false);
      expect(ticks(wrapper)).toEqual([false, false, true]);
      const result = several({ state: 'DONE', finished_at: '2026-12-24T13:01:00Z' });
      result.items[0].status = 'CANCELLED';
      result.items[1].status = 'DONE';
      mocked.pressProposal.mockResolvedValue(result);
      await press('确认（1 项）');
      expect(mocked.pressProposal).toHaveBeenCalledExactlyOnceWith('p1', 'confirm', [2]);
      expect(refresh).toHaveBeenCalledWith([expect.objectContaining({ id: 'a2', title: 'HT90003-1' })]);
      expect(wrapper.text()).toContain('已执行 1 项');
      expect(wrapper.text()).toMatch(/HT90001\s*没选/);
      expect(wrapper.text()).toMatch(/HT90003-1\s*已执行/);
      expect(wrapper.text()).toMatch(/HT90005\s*没有执行/);
    });

    it('不是本人明说的默认不选，一条没选不能确认', async () => {
      const { wrapper } = open(several({ by_request: false }));
      expect(ticks(wrapper)).toEqual([false, false, false]);
      const confirm = wrapper.findAll('footer button')[0];
      expect(confirm.text()).toBe('确认（0 项）');
      expect(confirm.attributes('disabled')).toBeDefined();
      await wrapper.findAll('input[type="checkbox"]')[0].setValue(true);
      expect(ticks(wrapper)).toEqual([true, true, true]);
    });
  });

  describe('单价本人填', () => {
    const line = {
      id: 'l1',
      name: '前脚管',
      quantity: 200,
      by_area: true,
      area: '7.4200',
      price_unit: 'PIECE' as const
    };
    const tube = (state: 'PRICING' | 'WAITING', price: string | null, amount: string | null) => {
      const made = card({ label: '建喷塑外发单', state });
      made.items = [
        {
          ...made.items[0],
          title: 'HT90008',
          record: { type: 'OUTSOURCING', id: '', path: '' },
          prices: { lines: [{ ...line, unit_price: price, amount }], total: amount }
        }
      ];
      return made;
    };

    it('没填之前没有“确认”；填完由服务器算金额，再确认，确认不带单价', async () => {
      const { wrapper, press, buttons } = open(tube('PRICING', null, null));
      expect(wrapper.text()).toContain('等你填单价');
      expect(buttons()).toEqual(['取消']);
      await wrapper.get('input[aria-label="前脚管单价"]').setValue('1.234');
      await wrapper.get('form').trigger('submit');
      expect(wrapper.get('[role="alert"]').text()).toContain('2位小数');
      expect(mocked.priceProposal).not.toHaveBeenCalled();
      mocked.priceProposal.mockResolvedValue(tube('WAITING', '7.77', '1554.00'));
      await wrapper.get('input[aria-label="前脚管单价"]').setValue(' 7.77 ');
      await wrapper.get('form').trigger('submit');
      await flushPromises();
      expect(mocked.priceProposal).toHaveBeenCalledExactlyOnceWith('p1', [
        { id: 'l1', unit_price: '7.77', price_unit: 'PIECE' }
      ]);
      expect(wrapper.text()).toContain('前脚管 200 支 × 7.77 元/支');
      expect(wrapper.text()).toContain('合计 ¥1554.00');
      expect(buttons()).toEqual(['确认', '取消']);
      mocked.pressProposal.mockResolvedValue(tube('WAITING', '7.77', '1554.00'));
      await press('确认');
      expect(mocked.pressProposal).toHaveBeenCalledExactlyOnceWith('p1', 'confirm', undefined);
    });

    it('按平方米算的写出面积', () => {
      const saved = tube('WAITING', '10.00', '74.20');
      saved.items[0].prices!.lines[0].price_unit = 'SQUARE_METER';
      expect(open(saved).wrapper.text()).toContain('前脚管 200 支（7.4200 ㎡） × 10.00 元/㎡');
    });

    it('改单价时不能确认，重新算完才行；出错不清掉正在填的', async () => {
      const saved = tube('WAITING', '7.77', '1554.00');
      const { wrapper, press, buttons } = open(saved);
      await press('改单价');
      expect(buttons()).toEqual(['取消']);
      mocked.priceProposal.mockRejectedValueOnce(new Error('x'));
      mocked.pollTurn.mockResolvedValue({
        id: 't1',
        conversation_id: 'c1',
        picks: [],
        proposals: [structuredClone(saved)],
        tasks: []
      } as never);
      const input = wrapper.get<HTMLInputElement>('input[aria-label="前脚管单价"]');
      await input.setValue('8.88');
      await wrapper.get('form').trigger('submit');
      await flushPromises();
      expect(wrapper.get<HTMLInputElement>('input[aria-label="前脚管单价"]').element.value).toBe('8.88');
      expect(wrapper.get('[role="alert"]').text()).toBe('没有成功，请再试一次。');
      await press('不改了');
      expect(wrapper.find('[role="alert"]').exists()).toBe(false);
      expect(buttons()).toEqual(['确认', '取消']);
      expect(wrapper.text()).toContain('7.77 元/支');
    });
  });

  it('放过了 15 分钟自动变成已过期，不能再点确认', async () => {
    const { wrapper, buttons } = open(card());
    vi.advanceTimersByTime(16 * 60_000);
    await flushPromises();
    expect(wrapper.text()).toContain('已过期');
    expect(buttons()).toEqual(['重新准备']);
  });

  it('撤回多出一张卡，执行后原来那张不能再撤回', async () => {
    const { wrapper, press, store } = open(done);
    vi.spyOn(ElMessage, 'info').mockReturnValue(undefined as never);
    const reverse = card({ id: 'p2', label: '恢复生产任务', reverses_id: 'p1' });
    mocked.pressProposal.mockResolvedValueOnce(reverse);
    await press('撤回');
    expect(wrapper.text()).toContain('恢复生产任务');
    mocked.pressProposal.mockResolvedValueOnce({ ...reverse, state: 'DONE' });
    mocked.pollTurn.mockResolvedValue({
      ...store.turns[0],
      picks: [],
      proposals: [
        { ...done, can_undo: false },
        { ...reverse, state: 'DONE', can_undo: false }
      ]
    });
    await press('确认');
    expect(mocked.pressProposal).toHaveBeenLastCalledWith('p2', 'confirm', undefined);
    expect(wrapper.findAll('button').map(button => button.text())).not.toContain('撤回');
  });

  it('出错时提示，并以服务器为准', async () => {
    const { wrapper, press, store } = open(card());
    const tip = vi.spyOn(ElMessage, 'error').mockReturnValue(undefined as never);
    mocked.pressProposal.mockRejectedValue(new Error('x'));
    mocked.pollTurn.mockResolvedValue({ ...store.turns[0], proposals: [card({ state: 'CANCELLED' })] });
    await press('确认');
    expect(tip).toHaveBeenCalled();
    expect(wrapper.text()).toContain('已取消');
    expect(refresh).not.toHaveBeenCalled();
  });
});
