import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { fetchWageScheme } from '@/api/workshopReporting';
import { useAssistantStore } from '@/store/modules/assistant';
import type { AssistantProposal, AssistantTurn } from '@/types/assistant';
import WageCard from './wage-card.vue';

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
  decides: true,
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
      components: { WageCard },
      setup: () => ({ store }),
      template: '<WageCard v-for="card in store.turns[0].proposals" :key="card.id" :proposal="card" turn-id="t1" />'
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

describe('审核工价的卡', () => {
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
      revision: 2
    });
    expect(refresh).toHaveBeenCalledExactlyOnceWith([{ ...record, title: 'HT90001' }]);
    expect(wrapper.text()).toContain('接下来等总经理（秦示例）批准');
    expect(wrapper.text()).not.toContain('焊接');
    expect(button('批准')).toBeUndefined();
  });

  it('明细没取到就没有批准和退回，重试以后才有', async () => {
    vi.mocked(fetchWageScheme).mockRejectedValueOnce(new Error('x'));
    const { wrapper, button, press } = await open();
    expect(wrapper.get('[role="alert"]').text()).toContain('工价明细没有取到。');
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
      revision: 2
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
    expect(mocked.decideProposal).toHaveBeenLastCalledWith('p1', expect.objectContaining({ revision: 4 }));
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
});
