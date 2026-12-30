<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue';
import { ElMessage } from 'element-plus';
import { Close } from '@element-plus/icons-vue';
import { createClientUuid } from '@/utils/clientUuid';
import { formatAmount } from '@/utils/format';
import type { BizFile } from '@/types/businessPurchasing';
import { RED_LABELS } from '../../shared/emphasis';
import FilePicker from '../../shared/file-picker.vue';
import RichText from '../../shared/rich-text.vue';
import { useBlanks } from '../blanks';
import { isWrong, lineAmount, newLine, newProduct } from '../order-model';
import type { Draft, DraftLine, DraftProduct } from '../order-model';
import { cleanNumber, isTable, parsePastedLines } from '../paste-lines';
import type { PasteColumn } from '../paste-lines';
import DateBlank from './date-blank.vue';
import LastPrice from './last-price.vue';
import PhrasePop from './phrase-pop.vue';

/** 合同里的产品表，像 Excel 一样填：回车去下一行，上下键换行，整块粘贴；表格右边外侧写给自己看的 */
defineProps<{ orderId: string; totals: { quantity: number; cartons: number; amount: number } }>();
const form = defineModel<Draft>({ required: true });
const blank = useBlanks();
const root = useTemplateRef<HTMLElement>('root');
/** 正在填的产品，这时按 Ctrl+V 图片贴给它 */
const active = ref('');

const NUMBERS = { quantity: '数量', cartons: '件数', unit_price: '单价' } as const;
type NumberColumn = keyof typeof NUMBERS;
const batches = computed(() => (form.value.delivery_kind === 'BATCHES' ? form.value.batches : []));
const columns = computed(() => ({
  '--line-columns': `var(--w-color) var(--w-quantity) var(--w-cartons) ${'104px '.repeat(batches.value.length)}var(--w-price) var(--w-amount)`
}));
const money = (value: number) => (value ? formatAmount(value.toFixed(2), '') : '');
const batchTotal = (index: number) =>
  form.value.products
    .flatMap(product => product.lines)
    .filter(line => !line.is_sample)
    .reduce((sum, line) => sum + (Number(batches.value[index].quantities[line.key]) || 0), 0);

/** 离开格子时把千分位和货币符号去掉 */
function tidy(line: DraftLine, column: NumberColumn) {
  line[column] = (line[column].trim() && cleanNumber(line[column], column === 'quantity')) || line[column].trim();
}

function paste(event: ClipboardEvent, target: { product: DraftProduct; index: number; column: PasteColumn }) {
  const { product, index, column } = target;
  const text = event.clipboardData?.getData('text/plain') ?? '';
  if (!isTable(text)) return;
  event.preventDefault();
  const { rows, errors } = parsePastedLines(text, column);
  rows.forEach((row, offset) => {
    if (!product.lines[index + offset]) product.lines.push(newLine());
    Object.assign(product.lines[index + offset], row);
  });
  if (errors.length) {
    const samples = errors.slice(0, 3).map(item => item.text);
    ElMessage.warning(`有 ${errors.length} 格不是数字，已经标红：${samples.join('、')}`);
  }
}

/** 同一列的上一格、下一格；在产品最后一行按回车就加一个颜色 */
async function move(event: KeyboardEvent, product: DraftProduct) {
  const cell = (event.target as HTMLElement).closest<HTMLElement>('[data-column]');
  if (!cell || event.isComposing || event.keyCode === 229 || event.shiftKey || event.altKey) return;
  const step = { Enter: 1, ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (!step) return;
  event.preventDefault();
  const sameColumn = () => [
    ...(root.value?.querySelectorAll<HTMLElement>(`[data-column="${cell.dataset.column}"]`) ?? [])
  ];
  const last = product.lines[product.lines.length - 1];
  if (event.key === 'Enter' && cell.dataset.line === last.key) {
    product.lines.push(newLine());
    await nextTick();
  }
  const cells = sameColumn();
  const next = cells[cells.indexOf(cell) + step]?.querySelector<HTMLInputElement>('input, textarea');
  next?.focus();
  next?.select();
}

function copyProduct(index: number) {
  const source = form.value.products[index];
  form.value.products.splice(index + 1, 0, {
    ...source,
    id: null,
    key: createClientUuid(),
    specs: source.specs.map(row => ({ ...row })),
    images: [...source.images],
    lines: source.lines.map(line => ({ ...line, id: null, key: createClientUuid() }))
  });
}

function removeLine(product: DraftProduct, index: number) {
  product.lines.splice(index, 1);
  if (!product.lines.length) product.lines.push(newLine());
}

const removeProduct = (key: string) => {
  form.value.products = form.value.products.filter(row => row.key !== key);
};
const setColorImage = (line: DraftLine, files: BizFile[]) => {
  line.color_image = files[0] ?? null;
};
</script>

<template>
  <div ref="root" class="goods" :style="columns">
    <div class="goods-row goods-head">
      <span>品名</span>
      <span>产品图片</span>
      <span>详细描述</span>
      <div class="goods-lines">
        <div class="goods-line">
          <span>颜色</span>
          <span>数量</span>
          <span>件数</span>
          <div
            v-for="(batch, index) in batches"
            :key="batch.key"
            v-bind="blank(`batch:${batch.key}`)"
            class="batch-head"
          >
            第{{ index + 1 }}批
            <DateBlank
              v-model="batch.delivery_on"
              :since="form.signed_on ?? ''"
              placeholder="哪天交"
              :label="`第${index + 1}批交期`"
            />
          </div>
          <ElSelect v-model="form.taxed" aria-label="含税还是不含税">
            <ElOption label="含税工厂价" :value="true" />
            <ElOption label="不含税工厂价" :value="false" />
          </ElSelect>
          <span>总金额</span>
        </div>
      </div>
    </div>

    <section
      v-for="(product, productIndex) in form.products"
      :key="product.key"
      class="goods-product"
      data-testid="product"
      :aria-label="`第 ${productIndex + 1} 个产品`"
      @focusin="active = product.key"
      @pointerenter="active = product.key"
    >
      <div class="goods-row">
        <div v-bind="blank(`name:${product.key}`)" class="sheet-cell goods-name">
          <PhrasePop kind="PRODUCT" :text="product.name" @pick="product.name = $event">
            <ElInput v-model="product.name" type="textarea" autosize maxlength="200" aria-label="品名" />
          </PhrasePop>
        </div>
        <div class="goods-image">
          <FilePicker v-model="product.images" label="产品图片" large :pasting="active === product.key" />
        </div>
        <div class="goods-specs">
          <div v-for="(row, index) in product.specs" :key="index" class="spec" :class="{ 'is-empty': !row.value }">
            <PhrasePop
              kind="LABEL"
              :text="row.label"
              :used="product.specs.filter(item => item !== row).map(item => item.label)"
              @pick="row.label = $event"
            >
              <input
                v-model="row.label"
                class="spec-label"
                :class="{ 'is-red': RED_LABELS.has(row.label) }"
                maxlength="50"
                :aria-label="`第 ${index + 1} 项规格的名称`"
              />
            </PhrasePop>
            <PhrasePop kind="SPEC" :label="row.label" :text="row.value" @pick="row.value = $event">
              <RichText v-model="row.value" class="spec-value" :label="row.label || '规格内容'" />
            </PhrasePop>
          </div>
          <div v-if="product.note || active === product.key" class="spec">
            <span class="spec-label">备注</span>
            <PhrasePop kind="NOTE" :text="product.note" @pick="product.note = $event">
              <ElInput v-model="product.note" type="textarea" autosize maxlength="5000" aria-label="备注" />
            </PhrasePop>
          </div>
          <ElButton size="small" @click="product.specs.push({ label: '', value: '' })">加一项规格</ElButton>
        </div>
        <div class="goods-lines" @keydown="move($event, product)">
          <div v-for="(line, index) in product.lines" :key="line.key" class="goods-line" data-testid="line">
            <div class="sheet-cell goods-color" data-column="color" :data-line="line.key">
              <ElInput
                v-model="line.color"
                type="textarea"
                autosize
                maxlength="300"
                :placeholder="line.is_sample ? '比如：产前样' : ''"
                aria-label="颜色"
                @paste="paste($event, { product, index, column: 'color' })"
              />
              <FilePicker
                :model-value="line.color_image ? [line.color_image] : []"
                label="色卡图"
                :limit="1"
                tiny
                @update:model-value="setColorImage(line, $event)"
              />
            </div>
            <template v-for="column in ['quantity', 'cartons'] as const" :key="column">
              <div
                v-bind="blank(`${column}:${line.key}`)"
                class="sheet-cell is-number"
                :class="{ 'is-wrong': isWrong(line[column], column === 'quantity') }"
                :data-column="column"
                :data-line="line.key"
              >
                <input
                  v-model="line[column]"
                  inputmode="decimal"
                  :aria-label="NUMBERS[column]"
                  @change="tidy(line, column)"
                  @paste="paste($event, { product, index, column })"
                />
              </div>
            </template>
            <div
              v-for="(batch, batchIndex) in batches"
              :key="batch.key"
              v-bind="blank(`split:${line.key}`)"
              class="sheet-cell is-number"
              :class="{ 'is-wrong': isWrong(batch.quantities[line.key] ?? '', true) }"
              :data-column="`batch${batchIndex}`"
              :data-line="line.key"
            >
              <input
                v-if="!line.is_sample"
                v-model="batch.quantities[line.key]"
                inputmode="numeric"
                :aria-label="`第${batchIndex + 1}批数量`"
              />
            </div>
            <div
              v-bind="blank(`unit_price:${line.key}`)"
              class="sheet-cell is-number"
              :class="{ 'is-wrong': !line.is_sample && isWrong(line.unit_price) }"
              data-column="unit_price"
              :data-line="line.key"
            >
              <span v-if="line.is_sample" class="sheet-text">样品</span>
              <input
                v-else
                v-model="line.unit_price"
                inputmode="decimal"
                aria-label="单价"
                @change="tidy(line, 'unit_price')"
                @paste="paste($event, { product, index, column: 'unit_price' })"
              />
            </div>
            <div class="goods-amount">
              {{ line.is_sample ? '' : money(lineAmount(line)) }}
              <button
                type="button"
                class="line-remove"
                tabindex="-1"
                aria-label="删除这一行"
                @click="removeLine(product, index)"
              >
                <ElIcon :size="12"><Close /></ElIcon>
              </button>
            </div>
          </div>
          <div class="goods-adds">
            <ElButton size="small" @click="product.lines.push(newLine())">加一个颜色</ElButton>
            <ElButton size="small" @click="product.lines.push(newLine(true))">加产前样、大货样</ElButton>
          </div>
        </div>
      </div>
      <aside class="goods-aside" aria-label="表格外面，不印在合同上">
        <p class="aside-price">
          上次
          <LastPrice :name="product.name" :supplier="form.supplier" :order-id="orderId" />
        </p>
        <ElInput
          v-model="product.internal_note"
          type="textarea"
          autosize
          maxlength="5000"
          placeholder="给自己看的，不印"
          aria-label="内部备注"
        />
        <div class="aside-actions">
          <ElButton size="small" @click="copyProduct(productIndex)">复制</ElButton>
          <ElButton v-if="form.products.length > 1" size="small" @click="removeProduct(product.key)">删除</ElButton>
        </div>
      </aside>
    </section>

    <div class="goods-row goods-total" v-bind="blank('products')">
      <ElButton size="small" @click="form.products.push(newProduct())">加一个产品</ElButton>
      <span></span>
      <span class="total-label">{{ form.taxed ? '含税工厂价总计' : '不含税工厂价总计' }}</span>
      <div class="goods-lines">
        <div class="goods-line">
          <span></span>
          <span>{{ totals.quantity || '' }}</span>
          <span>{{ totals.cartons || '' }}</span>
          <span v-for="(batch, index) in batches" :key="batch.key">{{ batchTotal(index) || '' }}</span>
          <span></span>
          <strong data-testid="total-amount">{{ money(totals.amount) }}</strong>
        </div>
      </div>
    </div>
  </div>
</template>
