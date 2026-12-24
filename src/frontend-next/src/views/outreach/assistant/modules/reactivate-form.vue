<script setup lang="ts">
import { computed, reactive } from 'vue';
import { Promotion } from '@element-plus/icons-vue';
import type { ReactivationInput, ReactivationOptions } from '@/types/outreach';

/** 激活沉睡客户：点选组成一段指令 */
const props = defineProps<{ options: ReactivationOptions; hasCompany: boolean; sending: boolean; error: string }>();
const emit = defineEmits<{ submit: [details: ReactivationInput] }>();

const form = reactive<ReactivationInput>({
  customer: '',
  last_product: '',
  last_month: '',
  last_price: '',
  now_price: '',
  reason: '',
  change: '',
  product: '',
  hook: 'LOW_MOQ',
  channel: 'EMAIL',
  note: ''
});
const ready = computed(() =>
  Boolean(form.last_product.trim() && form.last_month && form.reason && form.product && !props.sending)
);
const future = (day: Date) => day.getTime() > Date.now();
</script>

<template>
  <div class="reactivate-form">
    <ElAlert v-if="error" type="error" show-icon :closable="false" :title="error" />
    <div class="line">
      <template v-if="!hasCompany">
        <span>激活</span>
        <ElInput v-model="form.customer" class="w-220px!" aria-label="客户" placeholder="客户名称" maxlength="150" />
      </template>
      <span>上次买</span>
      <ElInput v-model="form.last_product" class="field" aria-label="上次买的产品" maxlength="150" />
      <span>时间</span>
      <ElDatePicker
        v-model="form.last_month"
        class="w-140px!"
        type="month"
        value-format="YYYY-MM"
        aria-label="上次成交的月份"
        :disabled-date="future"
      />
      <span>成交价</span>
      <ElInput v-model="form.last_price" class="w-110px!" aria-label="上次成交价" placeholder="美元" />
    </div>
    <div class="line">
      <span>停下来的原因</span>
      <ElSelect v-model="form.reason" class="w-150px!" aria-label="停下来的原因" placeholder="选择">
        <ElOption v-for="item in options.reasons" :key="item.value" :label="item.label" :value="item.value" />
      </ElSelect>
      <span>现在的变化</span>
      <ElInput v-model="form.change" class="field" aria-label="现在的变化" maxlength="300" />
    </div>
    <div class="line">
      <span>这次推</span>
      <ElSelect v-model="form.product" class="field" aria-label="这次推的产品" filterable placeholder="选择产品">
        <ElOption v-for="item in options.products" :key="item.value" :label="item.label" :value="item.value" />
      </ElSelect>
      <span>价格</span>
      <ElInput v-model="form.now_price" class="w-110px!" aria-label="这次的价格" placeholder="美元" />
      <span>拿</span>
      <ElSelect v-model="form.hook" class="w-130px!" aria-label="吸引点">
        <ElOption v-for="item in options.hooks" :key="item.value" :label="item.label" :value="item.value" />
      </ElSelect>
      <span>吸引他，发</span>
      <ElSelect v-model="form.channel" class="w-120px!" aria-label="用什么发">
        <ElOption v-for="item in options.channels" :key="item.value" :label="item.label" :value="item.value" />
      </ElSelect>
    </div>
    <div class="line">
      <span>补充</span>
      <ElInput v-model="form.note" class="field" aria-label="补充" maxlength="300" />
      <ElButton
        type="primary"
        :icon="Promotion"
        :loading="sending"
        :disabled="!ready"
        @click="emit('submit', { ...form })"
      >
        写消息
      </ElButton>
    </div>
  </div>
</template>

<style scoped lang="scss">
.reactivate-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.line {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;

  > span {
    flex: none;
  }
}

.field {
  flex: 1 1 200px;
  width: auto !important;
}
</style>
