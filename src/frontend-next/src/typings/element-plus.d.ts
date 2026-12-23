import type * as ElementPlus from 'element-plus';

type ElementComponents = {
  [Name in keyof typeof ElementPlus as Name extends `El${string}` ? Name : never]: (typeof ElementPlus)[Name];
};

interface TableColumnScope {
  // 表格行的类型由各页面的数据决定，Element Plus 推断不出来；从旧前端共用的组件都直接使用 row
  row: any;
  column: any;
  $index: number;
}

type TableColumn = new () => Omit<InstanceType<typeof ElementPlus.ElTableColumn>, '$slots'> & {
  $slots: {
    default?: (scope: TableColumnScope) => unknown;
    header?: (scope: Omit<TableColumnScope, 'row'>) => unknown;
    'filter-icon'?: (scope: { filterOpened: boolean }) => unknown;
    expand?: (scope: { expanded: boolean }) => unknown;
  };
};

declare module 'vue' {
  interface GlobalComponents extends Omit<ElementComponents, 'ElTableColumn'> {
    ElTableColumn: TableColumn;
  }

  interface GlobalDirectives {
    vLoading: typeof ElementPlus.ElLoadingDirective;
  }
}
