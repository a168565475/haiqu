<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, useTemplateRef } from 'vue';
import { useRouter } from 'vue-router';
import { formatAmount } from '@/utils/format';
import type { AttachmentUse, BizFile } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import PageState from '@/components/page/page-state.vue';
import FilePicker from '../shared/file-picker.vue';
import { focusBlank, provideBlanks } from './blanks';
import { groupMissing } from './missing';
import ClauseRow from './modules/clause-row.vue';
import ContractHead from './modules/contract-head.vue';
import DeliveryAside from './modules/delivery-aside.vue';
import DeliveryBlank from './modules/delivery-blank.vue';
import GoodsSheet from './modules/goods-sheet.vue';
import PackingBlank from './modules/packing-blank.vue';
import PaymentBlank from './modules/payment-blank.vue';
import { asAttachment } from './order-model';
import { depositOf } from './payment-model';
import { providePhrases } from './phrases';
import { useOrderEdit } from './use-order-edit';
import './sheet.scss';

const router = useRouter();
const edit = useOrderEdit();
const { orderId, loading, loadError, busy, saveError, problems, status, options, draft, totals } = edit;
const { payment, missing, handsOver, previewUrl, template, templateOutdated } = edit;
const page = useTemplateRef<HTMLElement>('page');
provideBlanks(missing);
providePhrases(computed(() => options.value?.phrases ?? []));

const NUMERALS = '一二三四五六七八九十';
const VARIABLES = ['{交期}', '{付款方式}', '{包装}'];
const terms = computed(() => draft.value?.clauses.map((clause, index) => ({ clause, index })) ?? []);
const originals = computed(() => new Map(template.value?.clauses.map(row => [row.key, row.body])));
const hasDeliveryAside = computed(() => ['AFTER_READY', 'TEXT'].includes(draft.value?.delivery_kind ?? ''));
/** 最多列四样，太多了看不过来 */
const gaps = computed(() => groupMissing(missing.value));
const jump = (key: string) => focusBlank(page.value, key);

const attachments = computed<BizFile[]>({
  get: () => draft.value?.attachments ?? [],
  set: files => {
    if (!draft.value) return;
    const known = new Map(draft.value.attachments.map(row => [row.id, row]));
    draft.value.attachments = files.map(file => known.get(file.id) ?? asAttachment(file));
  }
});
const previewing = computed({
  get: () => Boolean(previewUrl.value),
  set: shown => {
    if (!shown) edit.closePreview();
  }
});
const USES: { value: AttachmentUse; label: string }[] = [
  { value: 'APPENDIX', label: '印在合同后面' },
  { value: 'ARCHIVE', label: '只存档' }
];

const back = () =>
  router.push(
    orderId.value ? { name: 'biz-order-detail', params: { orderId: orderId.value } } : { name: 'biz-orders' }
  );

/** 还有空没填就跳到第一个空，不急着提交 */
async function generate() {
  if (handsOver.value) {
    // 别的空可以留给采购填，交给谁一定要定
    const buyer = missing.value.find(row => row.key === 'purchaser');
    if (!buyer) await edit.handOver();
    else jump(buyer.key);
    return;
  }
  if (missing.value.length) {
    await nextTick();
    jump(missing.value[0].key);
    return;
  }
  await edit.generate();
}

onMounted(edit.load);
onBeforeUnmount(edit.closePreview);
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="订单加载失败" @retry="edit.load">
    <section v-if="draft && options" class="h-full flex-col" aria-label="录订单">
      <div
        ref="page"
        class="contract-page min-h-0 flex-1"
        :style="{ '--batches': draft.delivery_kind === 'BATCHES' ? draft.batches.length : 0 }"
        :inert="Boolean(busy)"
      >
        <div class="contract-sheet">
          <ContractHead
            v-model="draft"
            :options="options"
            :focus-number="!orderId"
            @supplier-added="edit.addSupplier"
          />
          <template v-for="{ clause, index } in terms" :key="clause.key">
            <GoodsSheet v-if="clause.key === 'goods'" v-model="draft" :order-id="orderId" :totals="totals" />
            <ClauseRow
              v-else
              v-model="draft.clauses[index]"
              :number="NUMERALS[index] ?? String(index + 1)"
              :original="originals.get(clause.key)"
              :variable="VARIABLES.find(name => clause.body.includes(name))"
            >
              <template #default="{ look }">
                <DeliveryBlank
                  v-if="clause.body.includes('{交期}')"
                  v-model="draft"
                  :has-deposit="depositOf(payment, totals.amount) > 0"
                  :look="look"
                  @read="edit.applyDelivery"
                />
                <PaymentBlank
                  v-else-if="clause.body.includes('{付款方式}')"
                  v-model="draft"
                  v-model:payment="payment"
                  :total="totals.amount"
                  :template="template"
                  :look="look"
                />
                <PackingBlank
                  v-else
                  :model-value="clause.fill ?? ''"
                  :look="look"
                  @update:model-value="draft.clauses[index].fill = $event"
                />
              </template>
              <template v-if="hasDeliveryAside && clause.key === 'delivery'" #aside>
                <DeliveryAside v-model="draft" />
              </template>
            </ClauseRow>
          </template>
          <GoodsSheet v-if="!terms.length" v-model="draft" :order-id="orderId" :totals="totals" />
        </div>

        <section class="contract-extras" aria-label="不印在合同上的">
          <h2 class="mb-8px flex-y-center gap-12px font-600">
            不印在合同上
            <ElButton v-if="templateOutdated" link type="primary" @click="edit.useCurrentTemplate">
              条款有新的一版，换成新的
            </ElButton>
          </h2>
          <div class="grid grid-cols-2 gap-16px">
            <ElInput
              v-model="draft.internal_note"
              type="textarea"
              :autosize="{ minRows: 2 }"
              maxlength="5000"
              placeholder="备注"
              aria-label="备注"
            />
            <div>
              <div class="flex gap-8px">
                <span class="shrink-0 leading-48px">附件</span>
                <FilePicker v-model="attachments" label="附件" kind="document" />
              </div>
              <div v-for="row in draft.attachments" :key="row.id" class="mt-8px flex-y-center gap-12px">
                <span class="max-w-260px truncate" :title="row.name">{{ row.name }}</span>
                <ElRadioGroup v-model="row.use" size="small">
                  <ElRadio
                    v-for="use in USES"
                    :key="use.value"
                    :value="use.value"
                    :disabled="use.value === 'APPENDIX' && !row.content_type.startsWith('image/')"
                  >
                    {{ use.label }}
                  </ElRadio>
                </ElRadioGroup>
              </div>
            </div>
          </div>
        </section>
      </div>

      <div v-if="saveError || problems.length" class="shrink-0 pb-8px" role="alert">
        <ElAlert v-if="saveError" type="error" :title="saveError" :closable="false" show-icon />
        <ElAlert
          v-if="problems.length"
          type="warning"
          title="还不能生成合同"
          :closable="false"
          show-icon
          data-testid="problems"
        >
          <ul>
            <li v-for="row in problems" :key="row.message">{{ row.message }}</li>
          </ul>
        </ElAlert>
      </div>
      <footer class="flex shrink-0 items-center gap-8px border-t-1 border-line border-solid bg-surface px-16px py-8px">
        <strong class="font-600">{{ formatAmount(totals.amount.toFixed(2), '¥') }}</strong>
        <div v-if="gaps.length" class="ml-16px min-w-0 flex-y-center gap-4px" data-testid="gaps">
          <span class="shrink-0 text-secondary">还差</span>
          <ElButton
            v-for="gap in gaps.slice(0, 5)"
            :key="gap.key"
            class="ml-0!"
            link
            type="primary"
            @click="jump(gap.key)"
          >
            {{ gap.label }}
          </ElButton>
          <span v-if="gaps.length > 5" class="shrink-0 text-secondary">等 {{ gaps.length }} 样</span>
        </div>
        <ElButton class="ml-auto!" :disabled="Boolean(busy)" @click="back">返回</ElButton>
        <ElButton class="ml-0!" :loading="busy === 'preview'" :disabled="Boolean(busy)" @click="edit.preview">
          保存并预览
        </ElButton>
        <ElButton class="ml-0!" :loading="busy === 'save'" :disabled="Boolean(busy)" @click="edit.save">
          {{ status === 'DRAFT' ? '保存草稿' : '保存' }}
        </ElButton>
        <ElButton
          class="ml-0!"
          type="primary"
          :loading="busy === 'generate'"
          :disabled="Boolean(busy)"
          @click="generate"
        >
          {{ handsOver ? '交给采购' : '生成合同' }}
        </ElButton>
      </footer>
      <AppWindowDialog v-model="previewing" title="合同预览" :width="1100" :height="760">
        <iframe
          v-if="previewUrl"
          :src="`${previewUrl}#navpanes=0`"
          title="合同预览"
          class="h-full min-h-640px w-full border-0"
        ></iframe>
      </AppWindowDialog>
    </section>
  </PageState>
</template>
