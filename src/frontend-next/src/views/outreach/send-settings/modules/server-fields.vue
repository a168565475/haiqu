<script setup lang="ts">
import type { MailSecurity } from '@/types/outreach';
import { SECURITIES } from '../mailbox-form';

/** 服务器、加密、端口三项，发信和收信各用一组 */
defineProps<{ name: string; required?: boolean; placeholder?: string }>();
const host = defineModel<string>('host', { required: true });
const security = defineModel<MailSecurity>('security', { required: true });
const port = defineModel<number>('port', { required: true });
const emit = defineEmits<{ securityChange: [value: MailSecurity] }>();
</script>

<template>
  <ElFormItem :label="`${name}服务器`" :required="required">
    <ElInput v-model="host" :aria-label="`${name}服务器`" :placeholder="placeholder" />
  </ElFormItem>
  <ElFormItem :label="`${name}加密`">
    <ElSelect v-model="security" :aria-label="`${name}加密`" @change="emit('securityChange', $event)">
      <ElOption v-for="item in SECURITIES" :key="item.value" :label="item.label" :value="item.value" />
    </ElSelect>
  </ElFormItem>
  <ElFormItem :label="`${name}端口`">
    <ElInputNumber v-model="port" :aria-label="`${name}端口`" :min="1" :max="65535" :controls="false" />
  </ElFormItem>
</template>
