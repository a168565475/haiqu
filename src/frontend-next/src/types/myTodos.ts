import type { AssistantTodoGroup } from './assistant';

/** 右上角的数字：每类只有条数，没有明细。菜单角标已经有的不再算，写明用哪一个 */
export type MyTodoNumber = Pick<AssistantTodoGroup, 'label' | 'path' | 'guide' | 'late'> & {
  count?: number;
  /** 在菜单角标的哪一份里、叫什么 */
  badge?: ['counts' | 'plans' | 'outsourcing', string];
};

/** 页面上的一类：path 是整张列表，不带筛选 */
export type MyTodoGroup = Pick<AssistantTodoGroup, 'label' | 'count' | 'path' | 'rows' | 'late'>;

export interface MyTodos {
  groups: MyTodoGroup[];
  /** 没算出来的几类 */
  failed: string[];
}
