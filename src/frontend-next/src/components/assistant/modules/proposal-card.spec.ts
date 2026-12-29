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
  choices: [],
  picks: null,
  reason: '',
  outcome: '',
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
      record: { type: 'PRODUCTION_TASK', id: 'a1', path: '/production-tasks/a1' }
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
    expect(mocked.pressProposal).toHaveBeenCalledExactlyOnceWith('p1', 'confirm', {});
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
      expect(mocked.pressProposal).toHaveBeenCalledExactlyOnceWith('p1', 'confirm', { items: [2] });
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

  it('排产的工艺默认全勾，勾掉的不交；一样都不留不能确认', async () => {
    const rows = [
      { value: 'c1', label: '管材加工', on: true },
      { value: 'c2', label: '刺绣', on: true },
      { value: 'c3', label: '丝印', on: false }
    ];
    const plan = card({ label: '建排产', picks: { label: '工艺', rows } });
    plan.items[0]!.changes.push({ name: '工艺', before: '', after: '管材加工、刺绣' });
    const { wrapper, press } = open(plan);
    const boxes = () => wrapper.findAll<HTMLInputElement>('fieldset input');
    expect(boxes().map(box => box.element.checked)).toEqual([true, true, false]);
    expect(wrapper.text()).not.toContain('管材加工、刺绣');
    await boxes()[1]!.setValue(false);
    mocked.pressProposal.mockResolvedValue({ ...plan, state: 'DONE' });
    await boxes()[0]!.setValue(false);
    const confirm = wrapper.findAll('button').find(button => button.text() === '确认')!;
    expect(confirm.attributes('disabled')).toBeDefined();
    await boxes()[0]!.setValue(true);
    await press('确认');
    expect(mocked.pressProposal).toHaveBeenCalledExactlyOnceWith('p1', 'confirm', { picks: ['c1'] });
    expect(wrapper.find('fieldset').exists()).toBe(false);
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
    expect(mocked.pressProposal).toHaveBeenLastCalledWith('p2', 'confirm', {});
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
