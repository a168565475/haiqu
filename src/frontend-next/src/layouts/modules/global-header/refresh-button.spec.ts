import { nextTick } from 'vue';
import { mount } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';
import RefreshButton from './refresh-button.vue';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('顶栏网页新版按钮', () => {
  it('普通浏览器不渲染按钮', () => {
    const wrapper = mount(RefreshButton);
    expect(wrapper.find('button').exists()).toBe(false);
    wrapper.unmount();
  });

  it('收到新版通知才出现，用户点击才刷新，卸载时取消登记', async () => {
    const reload = vi.fn();
    const unsubscribe = vi.fn();
    let notify!: () => void;
    vi.stubGlobal('location', { reload });
    vi.stubGlobal('erpDesktop', {
      version: 1,
      onNewVersion(callback: () => void) {
        notify = callback;
        return unsubscribe;
      }
    });

    const wrapper = mount(RefreshButton);
    expect(wrapper.find('button').exists()).toBe(false);
    notify();
    await nextTick();
    expect(wrapper.get('button').text()).toBe('有新版，刷新');
    expect(reload).not.toHaveBeenCalled();
    await wrapper.get('button').trigger('click');
    expect(reload).toHaveBeenCalledTimes(1);
    wrapper.unmount();
    expect(unsubscribe).toHaveBeenCalledTimes(1);
  });

  it('挂载前已经有新版时直接显示', () => {
    vi.stubGlobal('erpDesktop', {
      version: 1,
      onNewVersion(callback: () => void) {
        callback();
        return vi.fn();
      }
    });
    const wrapper = mount(RefreshButton);
    expect(wrapper.get('button').text()).toBe('有新版，刷新');
    wrapper.unmount();
  });
});
