import { computed } from 'vue';
import { useAuthStore } from '@/stores/auth';

export function useLeadPermissions() {
  const auth = useAuthStore();
  const can = (permission: string) => computed(() => auth.hasPermission(`outreach.${permission}`));
  return {
    canView: can('view_leadcompany'),
    canCreate: can('add_leadcompany'),
    canChange: can('change_leadcompany'),
    canGenerate: can('add_sequence'),
    canFindSimilar: can('add_searchrun'),
    canAssist: can('add_assistantthread')
  };
}
