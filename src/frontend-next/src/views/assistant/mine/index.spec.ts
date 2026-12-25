import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import type {
  AssistantFile,
  AssistantMine,
  AssistantOwnAlias,
  AssistantSchedule,
  AssistantWatch
} from '@/types/assistant';
import MinePage from './index.vue';

vi.mock('@/api/assistant');
const mocked = vi.mocked(api);
const alias: AssistantOwnAlias = {
  id: 'a1',
  phrase: '大黑管',
  meaning: '黑色圆管',
  status: 'PRIVATE',
  status_label: '只对本人生效',
  created_at: '2026-12-24T06:00:00Z',
  last_used_at: null,
  role_status: ''
};
const shared: AssistantOwnAlias = { ...alias, id: 'a2', phrase: '普碳', status: 'APPROVED', status_label: '全厂可用' };
const habit = {
  id: 'h1',
  text: '先说超期的',
  created_at: '2026-12-24T06:00:00Z',
  last_used_at: null,
  role_status: ''
} as const;
const mine = (values: Partial<AssistantMine> = {}): AssistantMine => ({
  habits: [habit],
  aliases: [alias, shared],
  limit: 100,
  role_notes_enabled: false,
  roles: [],
  role_notes: [],
  ...values
});
/** 开放了岗位知识，而且有岗位 */
const buyer = (values: Partial<AssistantMine> = {}) =>
  mine({ role_notes_enabled: true, roles: [{ id: 'r1', name: '采购' }], ...values });

async function open(path = '/assistant/mine') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/assistant/mine', name: 'assistant-mine', component: MinePage }]
  });
  await router.push(path);
  const wrapper = mount(MinePage, { global: { plugins: [router, ElementPlus] }, attachTo: document.body });
  await flushPromises();
  const press = async (text: string, index = 0) => {
    await wrapper
      .findAll('.el-table__body button, .items-start button')
      .filter(button => button.text() === text)
      [index].trigger('click');
    await flushPromises();
  };
  return { wrapper, press, router };
}

/** 只看表格里真正的行；表格组件在隐藏层里还渲染了一份模板 */
const buttons = (wrapper: VueWrapper) => wrapper.findAll('.el-table__body button').map(button => button.text());

describe('记住了什么', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = '';
    setActivePinia(createPinia());
    mocked.fetchMine.mockResolvedValue(mine());
    mocked.fetchFiles.mockResolvedValue([]);
    mocked.fetchWatches.mockResolvedValue([]);
    mocked.fetchSchedules.mockResolvedValue([]);
  });

  it('从“做完了”的通知点进来：聊天窗打开那个对话，地址里不留编号', async () => {
    mocked.fetchConversation.mockResolvedValue({
      id: 'c9',
      title: '下周的单',
      last_turn_at: '',
      active: false,
      turns: []
    });
    const { router } = await open('/assistant/mine?conversation=c9');
    const assistant = useAssistantStore();
    expect(mocked.fetchConversation).toHaveBeenCalledWith('c9');
    expect([assistant.opened, assistant.title]).toEqual([true, '下周的单']);
    expect(router.currentRoute.value.fullPath).toBe('/assistant/mine');
  });

  it('列出叫法和习惯，全厂的不算自己的条数、也不能删', async () => {
    const { wrapper } = await open();
    expect(wrapper.text()).toContain('2 / 100 条');
    expect(wrapper.text()).toContain('先说超期的');
    expect(
      wrapper.findAll('.el-table__body button, .items-start button').filter(button => button.text() === '删除')
    ).toHaveLength(2);
  });

  it('提议全厂用以后可以撤回', async () => {
    const { wrapper, press } = await open();
    mocked.fetchMine.mockResolvedValue(mine({ aliases: [{ ...alias, status: 'PROPOSED', status_label: '待审核' }] }));
    await press('提议全厂用');
    expect(mocked.proposeAlias).toHaveBeenCalledWith('a1', true);
    expect(wrapper.text()).toContain('待审核');
    expect(wrapper.text()).toContain('撤回提议');
  });

  it('没有开放岗位知识时不显示约定，也不能提议给岗位', async () => {
    const { wrapper } = await open();
    expect(wrapper.text()).not.toContain('本岗位的约定');
    expect(wrapper.text()).not.toContain('提议给本岗位');
  });

  it('开放以后能看到本岗位的约定，不写是谁提的', async () => {
    mocked.fetchMine.mockResolvedValue(
      buyer({
        role_notes: [
          { id: 'n1', kind: 'NOTE', phrase: '', text: '超期按约定到货日算' },
          { id: 'n2', kind: 'ALIAS', phrase: '小铁管', text: '黑色 圆管 25' }
        ]
      })
    );
    const { wrapper } = await open();
    expect(wrapper.text()).toContain('采购，智能体按这些来查、来答');
    expect(wrapper.text()).toContain('超期按约定到货日算');
    expect(wrapper.text()).toContain('小铁管 = 黑色 圆管 25');
  });

  it('习惯和叫法都能提议给本岗位，再撤回', async () => {
    mocked.fetchMine.mockResolvedValue(buyer());
    const { wrapper, press } = await open();
    await press('提议给本岗位');
    expect(mocked.proposeAlias).toHaveBeenCalledWith('a1', true, true);
    mocked.fetchMine.mockResolvedValue(buyer({ aliases: [shared], habits: [{ ...habit, role_status: 'PROPOSED' }] }));
    await press('提议给本岗位', 1);
    expect(mocked.proposeHabit).toHaveBeenCalledWith('h1', true);
    expect(wrapper.text()).toContain('已提议给本岗位，待审核');
    await press('撤回岗位提议');
    expect(mocked.proposeHabit).toHaveBeenLastCalledWith('h1', false);
  });

  it('管理员已经处理过的、没有岗位的，不再给提议按钮', async () => {
    mocked.fetchMine.mockResolvedValue(buyer({ aliases: [], habits: [{ ...habit, role_status: 'APPROVED' }] }));
    const first = await open();
    expect(first.wrapper.text()).toContain('本岗位已在用');
    expect(buttons(first.wrapper)).toEqual(['删除']);
    first.wrapper.unmount();
    mocked.fetchMine.mockResolvedValue(buyer({ roles: [] }));
    const second = await open();
    expect(second.wrapper.text()).toContain('你还没有分配岗位');
    expect(buttons(second.wrapper)).not.toContain('提议给本岗位');
  });

  it('删除前要确认，取消就不删', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    const { press } = await open();
    await press('删除');
    expect(mocked.forget).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    await press('删除', 1);
    expect(mocked.forget).toHaveBeenCalledWith('HABIT', 'h1');
    expect(mocked.fetchMine).toHaveBeenCalledTimes(2);
  });

  it('对话栏里撤销后跟着更新', async () => {
    const { wrapper } = await open();
    mocked.fetchMine.mockResolvedValue(mine({ habits: [] }));
    await useAssistantStore().undoRemembered('t1', { id: 'h1', kind: 'HABIT', text: habit.text });
    await flushPromises();
    expect(wrapper.text()).not.toContain('先说超期的');
  });

  it('文件可以下载和删除', async () => {
    const file: AssistantFile = {
      id: 'f1',
      kind: 'EXPORT',
      name: '库存.xlsx',
      size_bytes: 2048,
      state: 'READY',
      error: '',
      created_at: '2026-12-24T06:00:00Z',
      expires_at: '2027-01-23T06:00:00Z'
    };
    mocked.fetchFiles.mockResolvedValue([file]);
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    const { press } = await open();
    await press('下载');
    expect(mocked.downloadFile).toHaveBeenCalledWith(file);
    await press('删除', 2);
    expect(mocked.deleteFile).toHaveBeenCalledWith('f1');
  });

  it('盯着的事：在盯的能取消，结束的写明结果', async () => {
    const watching: AssistantWatch = {
      id: 'w1',
      kind: 'ARRIVAL',
      kind_label: '采购到货',
      task_number: 'HT90002',
      what: 'HT90002 的坐垫布到齐',
      status: 'ACTIVE',
      status_label: '在盯',
      active: true,
      result: '',
      expires_at: '2099-01-24T06:00:00Z',
      created_at: '2026-12-25T06:00:00Z',
      finished_at: null
    };
    const gone: AssistantWatch = {
      ...watching,
      id: 'w2',
      status: 'ENDED',
      status_label: '盯不了了',
      active: false,
      result: 'HT90001 查不到了'
    };
    mocked.fetchWatches.mockResolvedValue([watching, gone]);
    const { wrapper, press } = await open();
    expect(wrapper.text()).toContain('HT90002 的坐垫布到齐');
    expect(wrapper.text()).toContain('2099-01-24');
    expect(wrapper.text()).toContain('HT90001 查不到了');
    expect(wrapper.text()).not.toContain('再盯 30 天'); // 快到期才给
    mocked.changeWatch.mockResolvedValue({ ...watching, status: 'CANCELLED', status_label: '已取消', active: false });
    mocked.fetchWatches.mockResolvedValue([gone]);
    await press('不盯了');
    expect(mocked.changeWatch).toHaveBeenCalledWith('w1', 'stop');
    expect(wrapper.text()).not.toContain('2099-01-24'); // 重新取过了
  });

  it('定时报：能取消，取消后重新取', async () => {
    const item: AssistantSchedule = {
      id: 's1',
      what: 'BRIEF',
      label: '每日简报',
      when: '每天 08:00',
      active: true,
      stopped_why: '',
      next_at: '2026-12-26T00:00:00Z',
      last_run_at: null,
      created_at: '2026-12-25T06:00:00Z'
    };
    mocked.fetchSchedules.mockResolvedValue([item]);
    const { wrapper, press } = await open();
    expect(wrapper.text()).toContain('每日简报');
    expect(wrapper.text()).toContain('2026-12-26 08:00');
    mocked.stopSchedule.mockResolvedValue({ ...item, active: false, stopped_why: '你取消了' });
    mocked.fetchSchedules.mockResolvedValue([]);
    await press('不报了');
    expect(mocked.stopSchedule).toHaveBeenCalledWith('s1');
    expect(wrapper.text()).not.toContain('2026-12-26 08:00');
  });

  it('通知里没有对话的，只打开这一页', async () => {
    const { router } = await open('/assistant/mine?conversation=00000000-0000-0000-0000-000000000000');
    expect(mocked.fetchConversation).not.toHaveBeenCalled();
    expect(router.currentRoute.value.query).toEqual({});
  });

  it('加载失败可以重试', async () => {
    mocked.fetchMine.mockRejectedValueOnce(new Error('断网'));
    const { wrapper, press } = await open();
    expect(wrapper.text()).toContain('加载失败');
    await press('重试');
    expect(wrapper.text()).toContain('大黑管');
  });
});
