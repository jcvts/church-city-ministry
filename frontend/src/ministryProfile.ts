export type MinistryProfile = {
  church_name: string
  ministry_name: string
}

export type MinistrySetupStatus = MinistryProfile & {
  setup_completed: boolean
  active_rooms: number
  active_recurring_services: number
  active_pagers: number
  pager_required: boolean
  active_volunteers: number
  active_volunteer_accounts: number
  planned_assignments: number
}

export type SetupSection =
  | 'rooms'
  | 'recurring'
  | 'pagers'
  | 'volunteers'
  | 'users'
  | 'schedule'

export const defaultMinistryProfile: MinistryProfile = {
  church_name: 'Church City Arapiraca',
  ministry_name: 'Ministério Kids',
}

export async function ministryRequest<T>(
  path: string,
  token?: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(path, {
    ...options,
    cache: 'no-store',
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    },
  })
  if (!response.ok) {
    if (response.status === 401) {
      throw new Error('Sua sessão expirou. Entre novamente.')
    }
    if (response.status === 403) {
      throw new Error('Esta configuração exige um administrador.')
    }
    if (response.status === 422) {
      throw new Error('Revise os dados informados.')
    }
    throw new Error('Não foi possível concluir a operação. Tente novamente.')
  }
  return (await response.json()) as T
}
