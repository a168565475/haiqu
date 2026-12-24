import { reactive, watch } from 'vue';
import { fetchMaterialCatalogs } from '@/api/materialCatalog';
import { bomCatalogCategories } from '@/components/products/materialSelection';
import type { BomLineInput } from '@/types/bom';
import type { BomDocument } from './use-bom-document';

/** 用料还在用已停用的旧品名时，查出合并后的新品名，标在那一行 */
export function useRetiredNames({ sections }: BomDocument) {
  const replacements = reactive(new Map<string, string>());

  function nameKey(line: BomLineInput) {
    const title = sections.value.find(section => section.lines.includes(line))?.title ?? '';
    return JSON.stringify([bomCatalogCategories[title], line.part_name]);
  }

  async function lookUp(key: string) {
    if (replacements.has(key)) return;
    replacements.set(key, '');
    const [category, name] = JSON.parse(key) as [string, string];
    try {
      const { data } = await fetchMaterialCatalogs({ category, q: name, page: 1, page_size: 1 });
      if (data[0]?.via_archived_name) replacements.set(key, data[0].name);
    } catch {
      // 查不到新名字时，仍会提示旧品名已停用
    }
  }

  watch(
    () => sections.value.flatMap(section => section.lines.filter(line => line.material_catalog_archived).map(nameKey)),
    keys => new Set(keys).forEach(lookUp),
    { immediate: true }
  );

  const replacementOf = (line: BomLineInput) => replacements.get(nameKey(line)) ?? '';

  function retiredNote(line: BomLineInput) {
    if (!line.material_catalog_archived) return '';
    const name = replacementOf(line);
    return name ? `已停用，改用：${name}` : '已停用，请重选品名';
  }

  return { replacementOf, retiredNote };
}

export type RetiredNames = ReturnType<typeof useRetiredNames>;
