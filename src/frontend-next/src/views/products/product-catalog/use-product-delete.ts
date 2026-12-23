import { ElMessage } from 'element-plus';
import {
  deleteProductCatalogName,
  fetchProductCatalogEditor,
  productCatalogError,
  saveProductCatalogEditor
} from '@/api/productCatalog';
import type { ProductCatalog } from '@/types/productCatalog';
import { useConfirm } from '../shared/use-confirm';

/** 删除一条产品；品名下只剩这一条时，品名一起删，免得留下空品名 */
export function useProductDelete(deleted: () => unknown) {
  const { confirming, confirmAction } = useConfirm();

  async function remove(product: ProductCatalog) {
    if (confirming.value) return;
    try {
      const { data, etag } = await fetchProductCatalogEditor(product.name_id);
      const last = data.products.every(item => item.id === product.id);
      const label = [data.name.name, product.item_number, product.specification].filter(Boolean).join(' ');
      const note = last ? '这个品名下只有这一条产品，品名会一起删除。' : '';
      if (!(await confirmAction(`确定删除“${label}”？${note}已被单据使用的产品无法删除。`, '删除产品', '删除'))) return;
      if (last) await deleteProductCatalogName(product.name_id, etag);
      else {
        await saveProductCatalogEditor(
          product.name_id,
          { name: data.name.name, products: [], delete_product_ids: [product.id] },
          etag
        );
      }
      ElMessage.success('产品已删除');
      await deleted();
    } catch (error) {
      ElMessage.error(productCatalogError(error));
    }
  }

  return { remove };
}
