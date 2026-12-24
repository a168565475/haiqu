import { DOMWrapper } from '@vue/test-utils';
import { expect, vi } from 'vitest';
import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';

/** 引导的气泡画在整个页面上，不在组件里面 */
export const page = new DOMWrapper(document.body);
export const bubble = () => page.find('[data-testid="step-guide"]');
export const guideList = () =>
  page
    .get('[data-testid="guide-list"]')
    .findAll('li')
    .map(item => item.text());

/** 点气泡里的按钮 */
export async function guideAction(label: string) {
  const button = page.findAll('.guide-action').find(item => item.text() === label);
  if (!button) throw new Error(`气泡里没有“${label}”，现在是：${bubble().exists() ? bubble().text() : '没有气泡'}`);
  await button.trigger('click');
}

/** 等引导说到这一步 */
export const sayGuide = (text: string) => vi.waitFor(() => expect(bubble().text()).toContain(text));

/** 单独看步骤时用的引导状态，和它现在说的那一步 */
export function guideContext(...settled: string[]): GuideContext {
  return { line: 0, settled: new Set(settled), settle: vi.fn(), release: vi.fn(), changeDoc: vi.fn() };
}
export const currentStep = (steps: GuideStep[]) => steps.find(step => !step.done)!;
