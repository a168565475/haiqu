/** 换到详情页以后接着做的事：打开预览、列出还差什么、去选供应商。用一次就清掉 */
export const openAfterLoad = new Map<string, 'preview' | 'check' | 'supplier'>();
