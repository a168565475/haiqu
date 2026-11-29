export function canViewEmployeeAssignments(hasPermission: (permission: string) => boolean) {
  return hasPermission('workshop_reporting.view_workreport')
    && (hasPermission('production_scheduling.view_productionschedule')
      || hasPermission('production_scheduling.view_all_productionschedule'))
}
