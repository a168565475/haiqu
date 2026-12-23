import type { VueWrapper } from '@vue/test-utils';
import { ElOption, ElSelect } from 'element-plus';

const slots = '<div><slot/><slot name="dropdown"/></div>';

/** 下拉菜单直接展开成按钮，点一下就等于选了这一项 */
export const accessStubs = {
  ElDropdown: {
    emits: ['command'],
    template: `<div @click="choose"><slot/><slot name="dropdown"/></div>`,
    methods: {
      choose(this: { $emit: (name: string, key: string) => void }, event: Event) {
        const item = (event.target as HTMLElement).closest<HTMLButtonElement>('[data-command]');
        if (item) this.$emit('command', item.dataset.command!);
      }
    }
  },
  ElDropdownMenu: { template: slots },
  ElDropdownItem: {
    props: ['disabled', 'command'],
    template: '<button :disabled="disabled" :data-command="command"><slot/></button>'
  },
  AppWindowDialog: {
    props: ['modelValue', 'title'],
    template: '<section v-if="modelValue" role="dialog"><h2>{{ title }}</h2><slot /><slot name="footer" /></section>'
  }
};

export const button = (wrapper: VueWrapper, name: string) =>
  wrapper.findAll('button').find(item => item.text() === name)!;

export const select = (wrapper: VueWrapper, label: string) =>
  wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === label)!;

export const optionValues = (wrapper: VueWrapper, label: string) =>
  select(wrapper, label)
    .findAllComponents(ElOption)
    .map(option => option.props('value'));

export const employeeIds = (wrapper: VueWrapper) =>
  wrapper.findAll('[data-employee-id]').map(item => item.attributes('data-employee-id'));

export const currentPage = (wrapper: VueWrapper) => wrapper.get('.el-pager .is-active').text();
