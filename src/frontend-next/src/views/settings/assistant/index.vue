<script setup lang="ts">
import { ref } from 'vue';
import AliasList from './modules/alias-list.vue';
import IssueList from './modules/issue-list.vue';
import RoleNoteList from './modules/role-note-list.vue';
import SettingsForm from './modules/settings-form.vue';
import UsageView from './modules/usage-view.vue';

const tab = ref<'settings' | 'usage' | 'issues' | 'aliases' | 'roles'>('settings');
</script>

<template>
  <section class="flex-col gap-12px" aria-label="企业智能体管理">
    <h1 class="text-20px font-600 leading-28px">企业智能体</h1>
    <ElTabs v-model="tab">
      <ElTabPane label="设置" name="settings"><SettingsForm /></ElTabPane>
      <ElTabPane label="用量" name="usage" lazy><UsageView /></ElTabPane>
      <ElTabPane label="错题" name="issues" lazy><IssueList /></ElTabPane>
      <ElTabPane label="公司叫法" name="aliases" lazy><AliasList /></ElTabPane>
      <ElTabPane label="岗位知识" name="roles" lazy><RoleNoteList /></ElTabPane>
    </ElTabs>
  </section>
</template>
