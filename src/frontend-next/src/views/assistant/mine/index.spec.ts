import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import type { AssistantFile, AssistantMine, AssistantOwnAlias } from '@/types/assistant';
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

  it('加载失败可以重试', async () => {
    mocked.fetchMine.mockRejectedValueOnce(new Error('断网'));
    const { wrapper, press } = await open();
    expect(wrapper.text()).toContain('加载失败');
    await press('重试');
    expect(wrapper.text()).toContain('大黑管');
  });
});
