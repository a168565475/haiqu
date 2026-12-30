<script setup lang="ts">
import { computed } from 'vue';
import { formatAmount, formatDate, formatQuantity } from '@/utils/format';
import type { OrderDetail, OrderLine, OrderProduct } from '@/types/businessPurchasing';
import { ROLES } from '../../order-edit/order-model';
import { RED_LABELS } from '../../shared/emphasis';
import FilePicker from '../../shared/file-picker.vue';
import RichView from '../../shared/rich-view.vue';

/** 合同原样，只看不改；和录单页是同一张纸，条款里的空已经填好 */
const props = defineProps<{ order: OrderDetail }>();
const people = computed(() => ROLES.map(role => ({ ...role, name: props.order.people[role.key]?.name ?? '' })));
/** 供货说明那一条就是产品表，排在它前面、后面的条款照原来的顺序 */
const goodsAt = computed(() => props.order.paper.clauses.findIndex(row => row.key === 'goods'));
const before = computed(() => props.order.paper.clauses.slice(0, Math.max(goodsAt.value, 0)));
const after = computed(() => props.order.paper.clauses.slice(goodsAt.value + 1));
const goods = computed(() => props.order.paper.clauses[goodsAt.value]);
const batches = computed(() => (props.order.delivery_kind === 'BATCHES' ? props.order.batches : []));
const specs = (product: OrderProduct) => product.specs.filter(row => row.value.trim());
const price = (line: OrderLine) => (line.is_sample ? '样品' : formatAmount(line.unit_price, ''));
</script>

<template>
  <article class="paper" aria-label="合同内容">
    <h2 class="title">购销合同</h2>
    <dl class="head">
      <dt>合同编号</dt>
      <dd>{{ order.order_no }}</dd>
      <template v-for="person in people" :key="person.key">
        <dt>{{ person.label }}</dt>
        <dd>{{ person.name }}</dd>
      </template>
      <dt>日期</dt>
      <dd>{{ order.signed_on ? formatDate(order.signed_on) : '' }}</dd>
      <dt>购货单位</dt>
      <dd class="is-party">{{ order.buyer_name }}</dd>
      <dt>供货单位</dt>
      <dd class="is-party">{{ order.supplier_name }}</dd>
    </dl>

    <section v-for="clause in before" :key="clause.key" class="clause">
      <strong>{{ clause.title }}：</strong>
      <RichView :text="clause.body" />
    </section>
    <p v-if="goods" class="clause">
      <strong>{{ goods.title }}：</strong>
      <RichView v-if="goods.body" :text="goods.body" />
    </p>
    <table class="goods">
      <thead>
        <tr>
          <th>品名</th>
          <th>图片</th>
          <th>规格要求</th>
          <th>颜色</th>
          <th v-for="batch in batches" :key="batch.id ?? ''">{{ formatDate(batch.delivery_on) }}</th>
          <th>数量</th>
          <th>件数</th>
          <th>{{ order.taxed ? '含税单价' : '单价' }}</th>
          <th>金额</th>
        </tr>
      </thead>
      <tbody v-for="product in order.products" :key="product.id ?? ''">
        <tr v-for="(line, index) in product.lines" :key="line.key">
          <td v-if="index === 0" :rowspan="product.lines.length" class="is-name">{{ product.name }}</td>
          <td v-if="index === 0" :rowspan="product.lines.length" class="is-picture">
            <FilePicker v-if="product.images.length" :model-value="product.images" label="产品图片" readonly large />
          </td>
          <td v-if="index === 0" :rowspan="product.lines.length">
            <p v-for="row in specs(product)" :key="row.label" class="spec">
              <span :class="{ 'is-red': RED_LABELS.has(row.label) }">{{ row.label }}</span>
              <RichView :text="row.value" />
            </p>
            <p v-if="product.note" class="spec">
              <span>备注</span>
              <span class="whitespace-pre-wrap">{{ product.note }}</span>
            </p>
          </td>
          <td class="whitespace-pre-wrap">
            {{ line.color }}
            <FilePicker v-if="line.color_image" :model-value="[line.color_image]" label="色卡" readonly />
          </td>
          <td v-for="batch in batches" :key="batch.id ?? ''" class="is-number">
            {{ formatQuantity(batch.quantities[line.key]) }}
          </td>
          <td class="is-number">{{ formatQuantity(line.quantity) }}</td>
          <td class="is-number">{{ formatQuantity(line.cartons) }}</td>
          <td class="is-number">{{ price(line) }}</td>
          <td class="is-number">{{ line.is_sample ? '' : formatAmount(line.amount, '') }}</td>
        </tr>
      </tbody>
      <tfoot>
        <tr>
          <th :colspan="4 + batches.length">合计</th>
          <td class="is-number">{{ formatQuantity(order.totals.quantity) }}</td>
          <td class="is-number">{{ formatQuantity(order.totals.cartons) }}</td>
          <td></td>
          <td class="is-number">{{ formatAmount(order.totals.amount, '') }}</td>
        </tr>
      </tfoot>
    </table>
    <section v-for="clause in after" :key="clause.key" class="clause">
      <strong>{{ clause.title }}：</strong>
      <RichView :text="clause.body" />
    </section>
    <p v-if="order.paper.footer" class="clause whitespace-pre-wrap">{{ order.paper.footer }}</p>
  </article>
</template>

<style scoped lang="scss">
.paper {
  --line: var(--erp-color-border-strong);

  overflow-x: auto;
  border: 1px solid var(--line);
  background: var(--erp-color-surface);
  color: var(--erp-color-text-primary);
  line-height: 22px;
}

.title {
  padding: 12px 0 10px;
  border-bottom: 1px solid var(--line);
  font-size: 22px;
  font-weight: 700;
  letter-spacing: 6px;
  line-height: 32px;
  text-align: center;
}

.head {
  display: grid;
  grid-template-columns: repeat(3, 76px minmax(0, 1fr));

  dt,
  dd {
    min-width: 0;
    padding: 6px 8px;
    border-right: 1px solid var(--line);
    border-bottom: 1px solid var(--line);
    overflow-wrap: anywhere;
  }

  dt {
    padding: 6px 4px;
    font-weight: 600;
    text-align: center;
  }

  dd:nth-of-type(3n):not(.is-party) {
    border-right: 0;
  }

  .is-party {
    grid-column: span 5;
    border-right: 0;
  }
}

.clause {
  padding: 8px 10px;
  border-bottom: 1px solid var(--line);

  &:last-child {
    border-bottom: 0;
  }

  strong {
    font-weight: 600;
  }
}

.goods {
  width: 100%;
  border-collapse: collapse;

  th,
  td {
    padding: 6px 8px;
    border-right: 1px solid var(--line);
    border-bottom: 1px solid var(--line);

    &:last-child {
      border-right: 0;
    }
  }

  th {
    font-weight: 600;
    text-align: center;
    white-space: nowrap;
  }

  .is-name {
    width: 104px;
    text-align: center;
  }

  .is-picture {
    width: 112px;
  }

  .is-number {
    font-variant-numeric: tabular-nums;
    text-align: right;
    white-space: nowrap;
  }
}

.spec {
  display: grid;
  gap: 8px;
  grid-template-columns: 72px minmax(0, 1fr);
}

.is-red {
  color: var(--erp-color-badge);
}
</style>
