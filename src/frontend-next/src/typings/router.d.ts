import 'vue-router';

declare module 'vue-router' {
  interface RouteMeta {
    requiresAuth?: boolean;
    /** erp：带菜单和页签的外壳；不填：整页 */
    layout?: 'erp';
    /** 对应菜单项的 key */
    activeMenu?: string;
    headerTitle?: string;
    breadcrumbs?: Array<{ label: string; to?: string }>;
    /** 页面把筛选条件写在地址栏；地址参数变化时不重建页面 */
    queryState?: boolean;
    /** 尚未迁移，跳到旧前端 */
    legacy?: boolean;
  }
}
