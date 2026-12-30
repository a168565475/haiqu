<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, useTemplateRef } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { ArrowDown } from '@element-plus/icons-vue';
import { formatAmount, formatDate } from '@/utils/format';
import { createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';
import type { AttachmentUse, BizFile } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import PageState from '@/components/page/page-state.vue';
import OrderFlow from '../order-detail/modules/order-flow.vue';
import { useOrderMenu } from '../order-detail/modules/use-order-menu';
import { useBizAccess } from '../shared/biz-access';
import { removeOrder } from '../shared/delete';
import FilePicker from '../shared/file-picker.vue';
import { openAfterLoad } from '../shared/open-after-load';
import { stageTone } from '../shared/order-status';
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

/** 一张订单就这一页：上面走到哪一步、能办什么，下面就是合同，能改的直接改 */
const route = useRoute();
const router = useRouter();
const access = useBizAccess();
const tabs = usePageTabsStore();
const tabId = createPageTab(route)?.id;
const edit = useOrderEdit();
const { orderId, loading, loadError, busy, saveError, problems, detail, etag, options, draft, totals } = edit;
const { readonly, dirty } = edit;
const { payment, missing, handsOver, previewUrl, template, templateOutdated } = edit;
const page = useTemplateRef<HTMLElement>('page');
const flow = useTemplateRef<InstanceType<typeof OrderFlow>>('flow');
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
/** 只看的时候，一样都没写就不列 */
const hasExtras = computed(() => {
  const data = draft.value;
  if (!data) return false;
  const { internal_note: note, products } = data;
  return Boolean(note || attachments.value.length || products.some(row => row.internal_note || row.images.length));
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

const facts = computed(() => {
  const data = detail.value;
  if (!data) return [];
  return [
    { label: '总金额', value: formatAmount(data.totals.amount, '¥') },
    ...(options.value?.sees_supplier ? [{ label: '供应商', value: data.row.supplier_name || '还没选' }] : []),
    { label: '交期', value: formatDate(data.row.delivery_on) },
    { label: '付款方式', value: data.payment_term === 'OTHER' ? data.payment_text : data.row.payment_label || '—' },
    ...(data.imported_from ? [{ label: '来自旧合同', value: data.imported_from }] : []),
    ...(data.status_reason ? [{ label: '原因', value: data.status_reason }] : [])
  ];
});
/** 新建、草稿一直要能存；别的单子改了才出来 */
const saving = computed(() => !readonly.value && (!detail.value || dirty.value || detail.value.status === 'DRAFT'));

async function stale() {
  if (dirty.value) {
    ElMessage.warning('别人刚改过这张订单。先把没保存的内容记下来，再刷新页面。');
    return;
  }
  ElMessage.warning('别人刚改过这张订单，已经刷新，请看过再操作。');
  await edit.load(true);
}
const { working, download, groups } = useOrderMenu({
  order: () => detail.value,
  etag: () => etag.value,
  flow,
  accept: edit.accept,
  stale,
  dirty: () => dirty.value
});
/** 删完回列表，把这个已经没有的页签关掉 */
async function remove() {
  if (!(await removeOrder(orderId.value))) return;
  await router.replace({ name: 'biz-orders' });
  if (!tabId) return;
  tabs.removeTab(tabId);
  tabs.persist();
}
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

/** 列表上点“选供应商”过来的，直接跳到那一格 */
onMounted(async () => {
  const choosing = openAfterLoad.get(orderId.value) === 'supplier';
  if (choosing) openAfterLoad.delete(orderId.value);
  await edit.load();
  if (!choosing) return;
  await nextTick();
  jump('supplier');
});
onBeforeUnmount(edit.closePreview);
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="订单加载失败" @retry="edit.load()">
    <section v-if="draft && options" class="h-full flex-col" aria-label="购销订单">
      <DetailHeader
        v-if="detail"
        class="mb-12px shrink-0"
        :title="detail.order_no || '未填订单号'"
        :status="{ label: detail.row.stage_label, tone: stageTone[detail.row.stage] }"
        :facts="facts"
      >
        <template #actions>
          <ElButton v-if="access('change_bizorder')" type="danger" plain @click="remove">删除</ElButton>
          <ElButton
            v-if="access('change_bizorder')"
            @click="router.push({ name: 'biz-order-copy-create', params: { sourceId: orderId } })"
          >
            复制
          </ElButton>
          <ElDropdown v-if="groups.length" trigger="click" max-height="480px" @command="(run: () => void) => run()">
            <ElButton type="primary" :loading="Boolean(busy || working)">
              操作
              <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
            </ElButton>
            <template #dropdown>
              <ElDropdownMenu>
                <template v-for="(rows, group) in groups" :key="group">
                  <ElDropdownItem
                    v-for="(item, index) in rows"
                    :key="item.key"
                    :command="item.run"
                    :divided="group > 0 && index === 0"
                  >
                    {{ item.label }}
                  </ElDropdownItem>
                </template>
              </ElDropdownMenu>
            </template>
          </ElDropdown>
        </template>
        <OrderFlow
          ref="flow"
          :order="detail"
          :etag="etag"
          :busy="busy || working"
          @changed="edit.accept"
          @stale="stale"
          @supplier="jump('supplier')"
          @generate="generate"
          @download="download"
        />
      </DetailHeader>

      <div
        ref="page"
        class="contract-page min-h-0 flex-1"
        :class="{ 'is-readonly': readonly }"
        :style="{ '--batches': draft.delivery_kind === 'BATCHES' ? draft.batches.length : 0 }"
      >
        <div class="contract-sheet" :inert="Boolean(busy) || readonly">
          <ContractHead
            v-model="draft"
            :options="options"
            :focus-number="!orderId"
            :supplier-chosen="detail?.steps.supplier.state === 'done'"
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

        <section v-if="!readonly || hasExtras" class="contract-extras" aria-label="不印在合同上的">
          <h2 class="mb-8px flex-y-center gap-12px font-600">
            不印在合同上
            <ElButton v-if="templateOutdated && !readonly" link type="primary" @click="edit.useCurrentTemplate">
              条款有新的一版，换成新的
            </ElButton>
          </h2>
          <dl v-if="readonly" class="inside">
            <template v-if="draft.internal_note">
              <dt>备注</dt>
              <dd class="whitespace-pre-wrap">{{ draft.internal_note }}</dd>
            </template>
            <template v-for="product in draft.products" :key="product.key">
              <template v-if="product.images.length || product.internal_note">
                <dt>{{ product.name || '产品' }}</dt>
                <dd>
                  <p v-if="product.internal_note" class="whitespace-pre-wrap">{{ product.internal_note }}</p>
                  <FilePicker v-if="product.images.length" :model-value="product.images" label="产品图片" readonly />
                </dd>
              </template>
            </template>
            <template v-if="attachments.length">
              <dt>附件</dt>
              <dd><FilePicker :model-value="attachments" label="附件" readonly /></dd>
            </template>
          </dl>
          <div v-else class="grid grid-cols-2 gap-16px" :inert="Boolean(busy)">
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
      <footer
        v-if="saving"
        class="flex shrink-0 items-center gap-8px border-t-1 border-line border-solid bg-surface px-16px py-8px"
      >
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
        <ElButton
          v-if="!detail"
          class="ml-auto!"
          :disabled="Boolean(busy)"
          @click="router.push({ name: 'biz-orders' })"
        >
          返回
        </ElButton>
        <ElButton v-else class="ml-auto!" :disabled="Boolean(busy) || !dirty" @click="edit.discard">放弃修改</ElButton>
        <ElButton class="ml-0!" :loading="busy === 'preview'" :disabled="Boolean(busy)" @click="edit.preview">
          保存并预览
        </ElButton>
        <ElButton
          class="ml-0!"
          :type="detail ? 'primary' : undefined"
          :loading="busy === 'save'"
          :disabled="Boolean(busy) || Boolean(detail && !dirty)"
          @click="edit.save"
        >
          {{ detail ? '保存' : '保存草稿' }}
        </ElButton>
        <ElButton
          v-if="!detail"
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

<style scoped lang="scss">
.inside {
  display: grid;
  gap: 8px 12px;
  grid-template-columns: max-content minmax(0, 1fr);

  dt {
    color: var(--erp-color-text-secondary);
  }
}
</style>
