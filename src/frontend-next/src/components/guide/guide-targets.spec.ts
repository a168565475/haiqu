import { afterEach, expect, it } from 'vitest';
import { firstInput, inputBox } from './guide-targets';

afterEach(() => {
  document.body.innerHTML = '';
});

it('名称里有引号也找得到，跳过不能填的', () => {
  const field = (label: string, disabled = false) => {
    const box = document.createElement('div');
    box.className = 'el-input';
    const input = document.createElement('input');
    input.setAttribute('aria-label', label);
    input.disabled = disabled;
    box.append(input);
    document.body.append(box);
    return box;
  };
  field('4分管本次数量', true);
  const pipe = field('1/2"管\\本次数量');
  expect(inputBox('1/2"管\\本次数量')()).toBe(pipe);
  expect(firstInput('本次', 'body')()).toBe(pipe.firstElementChild);
});
