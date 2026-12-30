import { afterEach, describe, expect, it, vi } from 'vitest';
import { desktop } from './desktop';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('电脑端网页接口', () => {
  it('普通浏览器、没有有效版本号的接口都按浏览器处理', () => {
    expect(desktop()).toBeUndefined();
    const invalid = [{}, { version: '2' }, { version: 0, onNewVersion: vi.fn() }, { version: Number.NaN }];
    for (const api of invalid) {
      vi.stubGlobal('erpDesktop', api);
      expect(desktop()).toBeUndefined();
    }
  });

  it.each([1, 2, 3])('第 %i 版按实际能力使用，没有新版按钮接口也能收心跳', version => {
    const onHeartbeat = vi.fn();
    vi.stubGlobal('erpDesktop', { version, onHeartbeat });
    const api = desktop();
    expect(api?.version).toBe(version);
    api?.onNewVersion(vi.fn())();
    api?.onHeartbeat?.(vi.fn());
    expect(onHeartbeat).toHaveBeenCalledOnce();
  });

  it('识别带新版通知的第 1 版接口', () => {
    const api = { version: 1, onNewVersion: vi.fn() };
    vi.stubGlobal('erpDesktop', api);
    expect(desktop()).toBe(api);
  });
});
