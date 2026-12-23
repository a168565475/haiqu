/** 逐个处理：后一个要等前一个完成，避免同一张单据的版本互相冲突 */
export const runInOrder = <Item>(items: Item[], task: (item: Item) => Promise<unknown>) =>
  items.reduce<Promise<unknown>>((previous, item) => previous.then(() => task(item)), Promise.resolve());
