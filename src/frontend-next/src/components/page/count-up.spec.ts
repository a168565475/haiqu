import { nextTick } from 'vue';
import { mount } from '@vue/test-utils';
import { afterEach, expect, it, vi } from 'vitest';
import CountUp from './count-up.vue';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('浏览器停掉动画时，到点仍显示真实数字，不停在 0', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  vi.stubGlobal('requestAnimationFrame', () => 1);
  vi.stubGlobal('cancelAnimationFrame', () => undefined);
  const wrapper = mount(CountUp, { props: { value: 3 } });
  expect(wrapper.text()).toBe('0');
  vi.advanceTimersByTime(1300);
  await nextTick();
  expect(wrapper.text()).toBe('3');
  wrapper.unmount();
});
