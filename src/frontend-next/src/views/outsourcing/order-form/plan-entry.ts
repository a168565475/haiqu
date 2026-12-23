/** 三个入口共用一页：喷塑（默认）、车缝（?category=cutting）、裁片丝印（单独的路由名） */
export function planEntry(routeName: unknown, category: unknown) {
  const printEntry = routeName === 'cut-piece-printing-new';
  const sewingEntry = !printEntry && category === 'cutting';
  const cutting = printEntry || sewingEntry;
  const shared = {
    printEntry,
    sewingEntry,
    cutting,
    categoryName: cutting ? '裁片' : '管材',
    materialName: cutting ? '辅料' : '五金',
    quantityUnit: cutting ? '套' : '支'
  };
  if (printEntry) {
    return {
      ...shared,
      craftCode: 'SCREEN_PRINTING',
      pendingScope: ':cut-piece-printing',
      submitText: '保存丝印外发单',
      missingCraft: '尚未配置丝印工艺'
    };
  }
  if (sewingEntry) {
    return {
      ...shared,
      craftCode: 'SEWING',
      pendingScope: ':cutting',
      submitText: '保存车缝外发单',
      missingCraft: '尚未配置车缝工艺'
    };
  }
  return { ...shared, craftCode: 'POWDER_COATING', pendingScope: '', submitText: '保存委外加工单', missingCraft: '' };
}

export type PlanEntryInfo = ReturnType<typeof planEntry>;
