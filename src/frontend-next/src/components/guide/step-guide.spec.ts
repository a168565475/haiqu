import { DOMWrapper, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { GuideStep } from '@/hooks/use-step-guide';
import StepGuide from './step-guide.vue';

const phases = ['选任务单', '填工价'];
const wrappers: ReturnType<typeof mount>[] = [];
const box = (x: number, y: number, width: number, height: number) => new DOMRect(x, y, width, height);
const nextFrame = () =>
  new Promise(resolve => {
    requestAnimationFrame(() => requestAnimationFrame(resolve));
  });
const page = new DOMWrapper(document.body);

let button: HTMLButtonElement;
let place = box(100, 300, 200, 32);
beforeEach(() => {
  button = document.createElement('button');
  button.getBoundingClientRect = () => place;
  document.body.append(button);
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  button.remove();
  place = box(100, 300, 200, 32);
});

function render(step: Partial<GuideStep> = {}) {
  const wrapper = mount(StepGuide, {
    props: {
      phases,
      step: { key: 'price', phase: 1, text: '填工价', done: false, target: () => button, ...step }
    },
    global: { plugins: [ElementPlus] }
  });
  wrappers.push(wrapper);
  return wrapper;
}

describe('引导的亮框和气泡', () => {
  it('平滑滚动被打字打断、目标还没露全时，过一会儿直接滚到位', async () => {
    const scroll = vi.fn();
    button.scrollIntoView = scroll;
    place = box(100, window.innerHeight + 200, 200, 32);
    render();
    expect(scroll).toHaveBeenLastCalledWith(expect.objectContaining({ behavior: 'smooth' }));
    await vi.waitFor(() => expect(scroll).toHaveBeenLastCalledWith(expect.objectContaining({ behavior: 'auto' })), {
      timeout: 2000
    });
    expect(scroll).toHaveBeenCalledTimes(2);
  });

  it('亮的是整张表时，把要填的那一格滚出来', () => {
    const field = document.createElement('input');
    field.getBoundingClientRect = () => box(window.innerWidth + 300, 100, 80, 32);
    const scroll = vi.fn();
    field.scrollIntoView = scroll;
    button.scrollIntoView = vi.fn();
    render({ reveal: () => field });
    expect(scroll).toHaveBeenCalledOnce();
    expect(button.scrollIntoView).not.toHaveBeenCalled();
  });

  it('写明第几步和要做什么，亮框套住目标', async () => {
    render({ tip: '只填数字', list: ['订中皮：0.5 元'] });
    await nextFrame();
    const text = page.get('[data-testid="step-guide"]').text();
    expect(text).toContain('第 2 步，共 2 步 · 填工价');
    expect(text).toContain('只填数字');
    expect(page.get('[data-testid="guide-list"]').text()).toBe('订中皮：0.5 元');
    const ring = page.get<HTMLElement>('.guide-ring').element;
    expect(ring.hidden).toBe(false);
    expect(ring.style.transform).toBe('translate(96px, 296px)');
    expect(ring.style.width).toBe('208px');
  });

  it('页面滚动后亮框跟过去；目标隐藏时收起亮框，气泡还在', async () => {
    render();
    await nextFrame();
    place = box(100, 200, 200, 32);
    await nextFrame();
    const ring = page.get<HTMLElement>('.guide-ring').element;
    expect(ring.style.transform).toBe('translate(96px, 196px)');
    place = box(0, 0, 0, 0);
    await nextFrame();
    expect(ring.hidden).toBe(true);
    expect(page.find('[data-testid="step-guide"]').exists()).toBe(true);
  });

  it('点气泡不抢走输入框的光标，按钮照常执行', async () => {
    const run = vi.fn();
    const wrapper = render({ action: { label: '选好了', run } });
    const bubble = page.get('[data-testid="step-guide"]');
    const press = new MouseEvent('mousedown', { bubbles: true, cancelable: true });
    bubble.get('.guide-action').element.dispatchEvent(press);
    expect(press.defaultPrevented).toBe(true);
    await bubble.get('.guide-action').trigger('click');
    expect(run).toHaveBeenCalledOnce();
    await bubble.get('[aria-label="关闭引导"]').trigger('click');
    expect(wrapper.emitted('close')).toHaveLength(1);
  });

  it('目标等列表加载完才出现时，也滚到眼前，而且只滚一次', async () => {
    let ready = false;
    place = box(100, 2000, 200, 32);
    const scroll = vi.fn();
    button.scrollIntoView = scroll;
    render({ target: () => (ready ? button : null) });
    await nextFrame();
    expect(scroll).not.toHaveBeenCalled();
    ready = true;
    await nextFrame();
    await nextFrame();
    expect(scroll).toHaveBeenCalledOnce();
  });

  it('同一步里点开了浮层，亮框移到浮层上', async () => {
    const panel = document.createElement('div');
    panel.getBoundingClientRect = () => box(400, 400, 220, 80);
    let opened = false;
    render({ target: () => (opened ? panel : button) });
    await nextFrame();
    document.body.append(panel);
    opened = true;
    const ring = page.get<HTMLElement>('.guide-ring').element;
    await vi.waitFor(() => expect(ring.style.transform).toBe('translate(396px, 396px)'));
    panel.remove();
  });

  it('关掉后不再逐帧计算', async () => {
    const wrapper = render();
    await nextFrame();
    const measure = vi.spyOn(button, 'getBoundingClientRect');
    wrapper.unmount();
    wrappers.pop();
    await nextFrame();
    expect(measure).not.toHaveBeenCalled();
  });
});
