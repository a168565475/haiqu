import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import type { AssistantAlias, AssistantFile } from '@/types/assistant';
import MinePage from './index.vue';

vi.mock('@/api/assistant');
const mocked = vi.mocked(api);
const alias: AssistantAlias = {
  id: 'a1',
  phrase: '大黑管',
  meaning: '黑色圆管',
  status: 'PRIVATE',
  status_label: '只对本人生效',
  created_at: '2026-12-24T06:00:00Z',
  last_used_at: null
};
const shared: AssistantAlias = { ...alias, id: 'a2', phrase: '普碳', status: 'APPROVED', status_label: '全厂可用' };
const habit = { id: 'h1', text: '先说超期的', created_at: '2026-12-24T06:00:00Z', last_used_at: null };

async function open() {
  const wrapper = mount(MinePage, { global: { plugins: [ElementPlus] }, attachTo: document.body });
  await flushPromises();
  const press = async (text: string, index = 0) => {
    await wrapper
      .findAll('.el-table__body button, .items-start button')
      .filter(button => button.text() === text)
      [index].trigger('click');
    await flushPromises();
  };
  return { wrapper, press };
}

describe('记住了什么', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = '';
    setActivePinia(createPinia());
    mocked.fetchMine.mockResolvedValue({ habits: [habit], aliases: [alias, shared], limit: 100 });
    mocked.fetchFiles.mockResolvedValue([]);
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
    mocked.proposeAlias.mockResolvedValue({ ...alias, status: 'PROPOSED', status_label: '待审核' });
    const { wrapper, press } = await open();
    await press('提议全厂用');
    expect(mocked.proposeAlias).toHaveBeenCalledWith('a1', true);
    expect(wrapper.text()).toContain('待审核');
    expect(wrapper.text()).toContain('撤回提议');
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
    mocked.fetchMine.mockResolvedValue({ habits: [], aliases: [alias, shared], limit: 100 });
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
