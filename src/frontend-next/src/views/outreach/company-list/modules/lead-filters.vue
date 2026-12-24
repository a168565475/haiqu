<script setup lang="ts">
import { computed } from 'vue';
import FilterField from '@/components/list/filter-field.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListSearch from '@/components/list/list-search.vue';
import type { LeadCompanyOptions } from '@/types/outreach';
import type { LeadFilters } from '../lead-query';
import { clearMoreFilters, moreFilterCount } from '../lead-query';

defineProps<{ options: LeadCompanyOptions | null; importFileName: string }>();
const emit = defineEmits<{ search: []; reset: [] }>();
const filters = defineModel<LeadFilters>({ required: true });

const moreCount = computed(() => moreFilterCount(filters.value));

function applyMore(close: () => void) {
  close();
  emit('search');
}

function removeTag(key: 'developed' | 'import_batch') {
  filters.value[key] = '';
  emit('search');
}
</script>

<template>
  <ListFilters label="筛选客户" :more-count="moreCount" @search="emit('search')" @reset="emit('reset')">
    <ListSearch
      v-model="filters.q"
      label="搜索公司名、域名、联系人邮箱"
      placeholder="公司名 / 域名 / 邮箱"
      @search="emit('search')"
    />
    <ElSelect v-model="filters.grade" aria-label="等级" placeholder="等级：全部" clearable>
      <ElOption label="未分级" value="NONE" />
      <ElOption v-for="item in options?.grades" :key="item.value" :label="item.label" :value="item.value" />
    </ElSelect>
    <ElSelect v-model="filters.letter_stage" aria-label="开发信" placeholder="开发信：全部" clearable>
      <ElOption v-for="item in options?.letter_stages" :key="item.value" :label="item.label" :value="item.value" />
    </ElSelect>
    <ElSelect v-model="filters.status" aria-label="状态" placeholder="状态：全部" clearable>
      <ElOption v-for="item in options?.statuses" :key="item.value" :label="item.label" :value="item.value" />
    </ElSelect>
    <ElSelect v-model="filters.owner" aria-label="负责人" placeholder="负责人：全部" clearable filterable>
      <ElOption label="我负责的" value="me" />
      <ElOption label="没有负责人" value="none" />
      <ElOption v-for="item in options?.owners" :key="item.value" :label="item.label" :value="item.value" />
    </ElSelect>
    <ElTag v-if="filters.developed === 'false'" closable type="info" @close="removeTag('developed')">未写开发信</ElTag>
    <ElTag v-if="filters.import_batch" closable type="info" data-testid="import-tag" @close="removeTag('import_batch')">
      导入：{{ importFileName || '指定批次' }}
    </ElTag>

    <template #more>
      <FilterField label="官网核验">
        <ElSelect v-model="filters.verify_status" placeholder="全部" clearable>
          <ElOption label="未核验" value="NONE" />
          <ElOption
            v-for="item in options?.verify_statuses"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </FilterField>
      <FilterField label="公司类型">
        <ElSelect v-model="filters.company_type" placeholder="全部" clearable>
          <ElOption v-for="item in options?.company_types" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </FilterField>
      <FilterField label="来源">
        <ElSelect v-model="filters.source_channel" placeholder="全部" clearable>
          <ElOption
            v-for="item in options?.source_channels"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </FilterField>
      <FilterField label="搜索方式">
        <ElSelect v-model="filters.search_method" placeholder="全部" clearable>
          <ElOption v-for="item in options?.search_methods" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </FilterField>
      <FilterField label="国家代码">
        <ElInput v-model="filters.country_code" maxlength="2" placeholder="两位字母，如 DE" clearable />
      </FilterField>
    </template>
    <template #moreFooter="{ close }">
      <ElButton @click="clearMoreFilters(filters)">重置</ElButton>
      <ElButton type="primary" @click="applyMore(close)">查询</ElButton>
    </template>
  </ListFilters>
</template>
