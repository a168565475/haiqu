import type { AuthUser } from '@/types/auth';
import type { DirectorWorkshop } from '@/types/workshopDirectorWorkbench';

const directorRoles: Array<[string, DirectorWorkshop]> = [
  ['METAL_DIRECTOR', 'METAL'],
  ['SEWING_DIRECTOR', 'SEWING'],
  ['ASSEMBLY_DIRECTOR', 'ASSEMBLY']
];

/** 车间主管只看自己车间；其他岗位不带车间 */
export function directorWorkshop(user: AuthUser | null): DirectorWorkshop | undefined {
  const codes = user?.effective_access?.roles.map(role => role.code) ?? [];
  return directorRoles.find(([code]) => codes.includes(code))?.[1];
}
