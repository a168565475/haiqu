import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/local-production-sync';
import LocalSyncButton from './local-sync-button.vue';

vi.mock('@/api/local-production-sync');

let wrapper: VueWrapper;
const alert = vi.spyOn(ElMessageBox, 'alert');
const confirm = vi.spyOn(ElMessageBox, 'confirm');
const result = { tasks: 12, boms: 34, rows: 5678, files: 2, seconds: 95 };

async function open() {
  wrapper = mount(LocalSyncButton, { global: { plugins: [ElementPlus] } });
  await flushPromises();
}
async function nextPoll() {
  await vi.advanceTimersByTimeAsync(2000);
  await flushPromises();
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  alert.mockResolvedValue('confirm' as never);
  confirm.mockResolvedValue('confirm' as never);
  vi.mocked(api.fetchLocalSync).mockResolvedValue({ state: 'idle' });
  vi.mocked(api.startLocalSync).mockResolvedValue({ id: 'a', state: 'running', step: '正在开始' });
});
afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
});

describe('同步正式站数据', () => {
  it('没有这个接口时不显示', async () => {
    vi.mocked(api.fetchLocalSync).mockRejectedValue(
      new AxiosError('', '', undefined, undefined, { status: 404 } as never)
    );
    await open();
    expect(wrapper.find('button').exists()).toBe(false);
  });

  it('不确认就不开始', async () => {
    confirm.mockRejectedValue('cancel');
    await open();
    await wrapper.find('button').trigger('click');
    await flushPromises();
    expect(api.startLocalSync).not.toHaveBeenCalled();
    expect(wrapper.text()).toBe('同步正式站数据');
  });

  it('确认后显示同步中，中途问不到也接着等，完了说结果', async () => {
    await open();
    await wrapper.find('button').trigger('click');
    await wrapper.find('button').trigger('click');
    await flushPromises();
    expect(api.startLocalSync).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).toBe('同步中');

    vi.mocked(api.fetchLocalSync).mockRejectedValueOnce(new Error('timeout'));
    await nextPoll();
    expect(wrapper.text()).toBe('同步中');

    vi.mocked(api.fetchLocalSync).mockResolvedValue({ id: 'a', state: 'done', result });
    await nextPoll();
    expect(wrapper.emitted('synced')).toHaveLength(1);
    expect(alert.mock.calls[0][0]).toBe(
      '已换成正式站的数据：12 张生产任务单、34 份 BOM，一共 5678 条记录，补了 2 个附件，用了 1 分 35 秒。'
    );
    expect(wrapper.text()).toBe('同步正式站数据');
  });

  it('失败时照原话说明', async () => {
    vi.mocked(api.fetchLocalSync).mockResolvedValue({ id: 'a', state: 'running' });
    await open();
    expect(wrapper.text()).toBe('同步中');
    vi.mocked(api.fetchLocalSync).mockResolvedValue({
      id: 'a',
      state: 'failed',
      message: '连不上。本机数据没有改动。'
    });
    await nextPoll();
    expect(alert.mock.calls[0][0]).toBe('连不上。本机数据没有改动。');
    expect(wrapper.emitted('synced')).toBeUndefined();
  });
});
