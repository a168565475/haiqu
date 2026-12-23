<script setup lang="ts">
import { computed } from 'vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListNotice from '../../shared/list-notice.vue';
import NoAccess from '../../shared/no-access.vue';
import CatalogTable from './catalog-table.vue';
import { differentAmounts, money } from './directory-amounts';
import EntriesTable from './entries-table.vue';
import { useLedgerDirectory } from './use-ledger-directory';

/** 历史旧账备查：先看原表目录，点单位或金额看原表逐笔 */
const directory = useLedgerDirectory();
const {
  allowed,
  accountCode,
  year,
  month,
  kind,
  page,
  pageSize,
  filter,
  catalog,
  entries,
  catalogError,
  entriesError,
  pendingCatalog,
  pendingEntries,
  selected,
  settlementDetail,
  canNavigate,
  erpTarget,
  scopeTitle,
  scoped,
  openAccount
} = directory;

const title = computed(() =>
  accountCode.value ? selected.value?.name || entries.value?.meta.name || '往来单位明细' : '供应商往来目录'
);
const loading = computed(() => (accountCode.value ? pendingEntries.value : pendingCatalog.value));

/** 目录写的开票合计与按开票日期加总不一致时，两个数都列出来 */
const invoiceNotice = computed(() => {
  const meta = entries.value?.meta;
  if (kind.value !== 'invoice' || !year.value || !meta) return '';
  const { directory_invoiced: listed, detail_invoiced: dated } = meta;
  if (listed === undefined || dated === undefined || !differentAmounts(listed, dated)) return '';
  return `${year.value} 年目录开票 ${money(listed)} 元，按开票日期合计 ${money(dated)} 元`;
});
const settlementNotice = computed(() => {
  const value = settlementDetail.value;
  if (!value) return undefined;
  return {
    type: differentAmounts(value.paid, value.month_paid) ? ('warning' as const) : ('info' as const),
    title: `${Number(month.value)} 月目录付款栏实付 ${money(value.paid)} 元，按实际付款日期当月合计 ${money(value.month_paid)} 元`,
    note: value.review_note,
    cells: value.source_matches?.replaceAll(`${accountCode.value}!`, '')
  };
});
</script>

<template>
  <NoAccess v-if="!allowed" message="无权查看供应商往来明细。" />
  <ListPage v-else :title="title">
    <template #actions>
      <RouterLink v-if="!accountCode || canNavigate" class="erp-link" :to="erpTarget">
        {{ accountCode ? '查看该户 ERP 往来' : 'ERP 月度往来' }}
      </RouterLink>
      <ElButton v-if="accountCode" @click="directory.showCatalog">返回往来目录</ElButton>
    </template>
    <template #filters>
      <ListFilters
        v-if="accountCode"
        label="筛选原表明细"
        @search="directory.searchEntries"
        @reset="directory.resetSearch"
      >
        <ListSearch
          v-model="filter"
          label="查询原表明细"
          placeholder="单号、品名、规格或原行号"
          @search="directory.searchEntries"
        />
        <span>{{ scopeTitle }}</span>
        <ElButton v-if="scoped" link type="primary" @click="openAccount(accountCode)">查看全部流水</ElButton>
        <span v-if="catalog" class="text-secondary">来源 {{ catalog.meta.source_name }}</span>
      </ListFilters>
      <div v-else class="flex-y-center flex-wrap gap-12px px-20px py-16px">
        <ElSelect
          model-value=""
          class="!w-260px"
          aria-label="选择往来单位"
          placeholder="选择往来单位"
          :loading="pendingCatalog"
          filterable
          @change="openAccount($event)"
        >
          <ElOption v-for="row in catalog?.data" :key="row.code" :value="row.code" :label="row.name" />
        </ElSelect>
        <span v-if="catalog" class="text-secondary">来源 {{ catalog.meta.source_name }} · 目录</span>
      </div>
    </template>
    <template #notice>
      <ListNotice :message="catalogError" retry-text="重新读取目录" @retry="directory.refreshCatalog" />
      <ListNotice
        :message="accountCode ? entriesError : ''"
        retry-text="重新读取明细"
        @retry="directory.refreshEntries"
      />
      <template v-if="accountCode && entries">
        <ElAlert
          v-if="settlementNotice"
          :type="settlementNotice.type"
          :closable="false"
          :title="settlementNotice.title"
        >
          <p v-if="settlementNotice.note">{{ settlementNotice.note }}</p>
          <p v-if="settlementNotice.cells">原表单元格 {{ settlementNotice.cells }}</p>
        </ElAlert>
        <ElAlert v-if="invoiceNotice" type="warning" :closable="false" :title="invoiceNotice" />
      </template>
    </template>

    <div v-loading="loading" class="min-h-0 flex-col flex-1">
      <EntriesTable
        v-if="accountCode && entries"
        :entries="entries"
        :page="page"
        :page-size="pageSize"
        @update:page="directory.navigate({ a_page: $event })"
        @update:page-size="directory.navigate({ a_size: $event, a_page: undefined })"
      />
      <CatalogTable v-else-if="!accountCode && catalog" :catalog="catalog" @open="openAccount" />
    </div>
  </ListPage>
</template>

<style scoped>
.erp-link {
  align-self: center;
  color: var(--erp-color-selected-text);
}
</style>
