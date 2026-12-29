import { describe, expect, it } from 'vitest';
import { currentStep, guideContext } from '@/test/guide';
import { assignSteps } from './assign-steps';
import type { AssignDialog } from './assign-steps';

const person = { id: '1', name: '员工甲', can_manage: true };
const dialog = (extra = {}) =>
  ({
    employees: [person],
    editing: [person],
    product: '',
    pickable: [],
    changes: [],
    needsLine: false,
    ...extra
  }) as unknown as AssignDialog;
const say = (extra = {}, ...settled: string[]) =>
  currentStep(assignSteps(dialog(extra), guideContext(...settled))).text;
const change = { add: [{}], remove: [] };

describe('教我派工', () => {
  it('从选人、选单、选工序到保存', () => {
    expect(say({ editing: [] })).toContain('点那个人后面的「派工」');
    expect(say()).toContain('「员工甲」做哪张生产任务单');
    expect(say({ product: 'p', pickable: [{}] })).toContain('做哪道工序');
    expect(say({ product: 'p', pickable: [{}], changes: [change] })).toContain('做哪道工序');
    expect(say({ product: 'p', pickable: [{}], changes: [change], needsLine: true }, 'operations')).toContain(
      '选装配线'
    );
    expect(say({ product: 'p', pickable: [{}], changes: [change] }, 'operations')).toContain('保存派工');
  });

  it('走不下去时说清原因', () => {
    expect(say({ employees: [{ ...person, can_manage: false }] })).toContain('还没有能派工的人');
    expect(say({ product: 'p' })).toContain('没有能派的工序，换一张');
  });
});
