import { proxyRefs } from 'vue';
import type { VueWrapper } from '@vue/test-utils';

/** 取出编辑页里的编辑器，ref 已展开，可以直接读写 */
export function editorOf<T>(wrapper: VueWrapper) {
  const { editor } = wrapper.vm as unknown as { editor: Record<string, unknown> };
  return proxyRefs(editor) as unknown as T;
}

/** shallowMount 时保留编辑页自己的小组件，只桩掉共用弹窗和 Element Plus */
export const editorParts = Object.fromEntries(
  [
    'PageState',
    'DetailHeader',
    'StatusTag',
    'BomPrint',
    'FactList',
    'EditorTabs',
    'QuantityBar',
    'ProductPanel',
    'MaterialPanel',
    'MaterialTable',
    'LineDialog',
    'MaterialMaintenance',
    'ProfileColumns',
    'HardwareColumns',
    'PlasticColumns',
    'FabricColumns',
    'CuttingColumns',
    'AuxiliaryColumns',
    'PackagingColumns',
    'NameColumn',
    'TextColumn',
    'InputColumn',
    'ImageColumn',
    'PurchaseColumn',
    'LegacySelectColumn',
    'LineColumn'
  ].map(name => [name, false])
);
