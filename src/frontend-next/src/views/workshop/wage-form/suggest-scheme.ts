/** 按产品名找名字对得上的工价方案：先找同名，再找产品名里包含的最长一个；对不上就不推荐 */
export function suggestScheme(productName: string, schemes: string[]): string | undefined {
  const product = productName.trim();
  if (!product) return undefined;
  if (schemes.includes(product)) return product;
  const [longest] = schemes
    .filter(name => name.length > 1 && product.includes(name))
    .sort((a, b) => b.length - a.length);
  return longest;
}
