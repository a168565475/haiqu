<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import BilingualSelect from '../../BilingualSelect.vue';
import type { useManualSearch } from '../use-search-launch';
import { useSearchPageContext } from '../use-search-page';

const props = defineProps<{ manual: ReturnType<typeof useManualSearch> }>();
const { busy, countryOptions, searchProducts, searchBuyerTypes, pinnedMarkets } = useSearchPageContext();
const { searchVisible, searchError, searchForm, maxCount, maxMarkets, startSearch } = props.manual;
</script>

<template>
  <AppWindowDialog v-model="searchVisible" title="搜索" :width="760" :close-on-click-modal="false">
    <ElAlert v-if="searchError" class="mb-12px!" type="error" show-icon :closable="false" :title="searchError" />
    <ElForm label-position="top" @submit.prevent>
      <div class="grid grid-cols-3 gap-x-16px">
        <ElFormItem :label="`国家（最多 ${maxMarkets} 个）`" required>
          <BilingualSelect
            v-model="searchForm.markets"
            :options="countryOptions"
            show-code
            :limit="maxMarkets"
            :pinned="pinnedMarkets"
            placeholder="选择国家"
          />
        </ElFormItem>
        <ElFormItem label="品类" required>
          <BilingualSelect
            v-model="searchForm.products"
            :options="searchProducts"
            allow-create
            placeholder="选择或输入"
          />
        </ElFormItem>
        <ElFormItem label="买家类型">
          <BilingualSelect
            v-model="searchForm.buyer_types"
            :options="searchBuyerTypes"
            allow-create
            placeholder="不限"
          />
        </ElFormItem>
      </div>
      <ElFormItem :label="`每个国家找（家，最多 ${maxCount}）`">
        <ElInputNumber v-model="searchForm.count" class="w-136px!" :min="1" :max="maxCount" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="searchVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="busy === 'search'" @click="startSearch">开始搜索</ElButton>
    </template>
  </AppWindowDialog>
</template>
