import { fetchProductCatalogs } from '@/api/productCatalog';
import type { ProductCatalog, ProductCatalogQuery } from '@/types/productCatalog';

/** 一行：主品类、品名，或挂在品名下的产品 */
export interface TreeRow {
  id: string;
  level: 0 | 1 | 2;
  label: string;
  /** 名称后面的小字：有多少下级，或唯一一个产品的货号 */
  note: string;
  /** 这一行就是一个产品时才有；品名下只有一个产品时，直接写在品名那一行 */
  product?: ProductCatalog;
  /** 有下级，可以收起 */
  foldable: boolean;
  open: boolean;
  /** 在同一个上级里排最后，竖线到这里为止 */
  last: boolean;
  /** 产品行：它的品名后面还有别的品名，主品类的竖线要从旁边穿过去 */
  passing: boolean;
}

/** 接口一次最多给 100 条 */
const BATCH = 100;

/** 归属要看完整，一个主品类不能被分页切成两半，所以一次读完 */
export async function fetchAllProducts(query: Pick<ProductCatalogQuery, 'q' | 'category_id'>) {
  const first = await fetchProductCatalogs({ ...query, page: 1, page_size: BATCH });
  const { total, total_pages: pages } = first.meta;
  const rest = await Promise.all(
    Array.from({ length: Math.max(0, pages - 1) }, (_, index) =>
      fetchProductCatalogs({ ...query, page: index + 2, page_size: BATCH })
    )
  );
  const data = [first, ...rest].flatMap(page => page.data);
  return { data, meta: { total, total_pages: 1 } };
}

function groupBy(products: ProductCatalog[], key: (product: ProductCatalog) => string) {
  const groups = new Map<string, ProductCatalog[]>();
  products.forEach(product => groups.set(key(product), [...(groups.get(key(product)) ?? []), product]));
  return [...groups.values()];
}

const itemLabel = (product: ProductCatalog) => product.item_number || product.product_code || '无货号';

function nameRows(members: ProductCatalog[], last: boolean, closed: ReadonlySet<string>): TreeRow[] {
  const [first] = members;
  const single = members.length === 1;
  const id = single ? first.id : `name:${first.name_id}`;
  const open = !single && !closed.has(id);
  const head: TreeRow = {
    id,
    level: 1,
    label: first.name,
    note: single ? first.item_number : `${members.length} 个产品`,
    product: single ? first : undefined,
    foldable: !single,
    open,
    last,
    passing: false
  };
  if (!open) return [head];
  const products = members.map((product, index): TreeRow => ({
    id: product.id,
    level: 2,
    label: itemLabel(product),
    note: '',
    product,
    foldable: false,
    open: false,
    last: index === members.length - 1,
    passing: !last
  }));
  return [head, ...products];
}

export const categoryRowId = (product: ProductCatalog) => `category:${product.category_id}`;

/** 主品类下面挂品名，品名下面挂产品；收起的只留上级那一行 */
export function treeRows(products: ProductCatalog[], closed: ReadonlySet<string>): TreeRow[] {
  return groupBy(products, product => product.category_id).flatMap(members => {
    const names = groupBy(members, product => product.name_id);
    const id = categoryRowId(members[0]);
    const open = !closed.has(id);
    const head: TreeRow = {
      id,
      level: 0,
      label: members[0].category_name,
      note: `${names.length} 个品名，${members.length} 个产品`,
      foldable: true,
      open,
      last: false,
      passing: false
    };
    if (!open) return [head];
    return [head, ...names.flatMap((group, index) => nameRows(group, index === names.length - 1, closed))];
  });
}
