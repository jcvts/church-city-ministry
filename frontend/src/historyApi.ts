export type AttendanceStatus =
  | 'present'
  | 'pending'
  | 'checked_out'
  | 'regularized'

export type HistoryChild = {
  id: string
  full_name: string
  birth_date: string
  is_active: boolean
}

export type HistoryOptions = {
  services: {
    id: string
    name: string
    starts_at: string
    is_cancelled: boolean
  }[]
  rooms: { id: string; name: string; is_active: boolean }[]
}

export type AttendanceHistoryItem = {
  attendance_id: string
  child_id: string
  child_name: string
  child_birth_date: string
  child_is_active: boolean
  family_id: string
  service_id: string
  service_name: string
  service_starts_at: string
  service_is_cancelled: boolean
  session_id: string
  room_id: string
  room_name: string
  room_is_active: boolean
  checked_in_at: string
  checked_out_at: string | null
  checked_out_by_guardian_id: string | null
  checked_out_by_guardian_name: string | null
  regularized_at: string | null
  regularized_by_user_id: string | null
  regularized_by_username: string | null
  pager_codes: string[]
  status: AttendanceStatus
}

export type AttendanceHistoryPage = {
  items: AttendanceHistoryItem[]
  total: number
  limit: number
  offset: number
}

export type HistoryFilters = {
  startDate: string
  endDate: string
  serviceId: string
  roomId: string
  childId: string
}

export const EMPTY_HISTORY_FILTERS: HistoryFilters = {
  startDate: '',
  endDate: '',
  serviceId: '',
  roomId: '',
  childId: '',
}

export const HISTORY_PAGE_SIZE = 25

export const HISTORY_STATUS_LABELS: Record<AttendanceStatus, string> = {
  present: 'Presente',
  pending: 'Pendente',
  checked_out: 'Retirada registrada',
  regularized: 'Regularizada',
}

export function buildHistoryUrl(
  childId: string | null,
  filters: HistoryFilters,
  offset: number,
): string {
  const path =
    childId === null
      ? '/api/admin/attendance-history'
      : `/api/children/${encodeURIComponent(childId)}/attendance-history`
  const params = new URLSearchParams({
    limit: String(HISTORY_PAGE_SIZE),
    offset: String(offset),
  })
  if (filters.startDate) params.set('start_date', filters.startDate)
  if (filters.endDate) params.set('end_date', filters.endDate)
  if (filters.serviceId) params.set('service_id', filters.serviceId)
  if (filters.roomId) params.set('room_id', filters.roomId)
  if (childId === null && filters.childId)
    params.set('child_id', filters.childId)
  return `${path}?${params}`
}

export type HistoryBreakdown = {
  key: string
  label: string
  attendance_count: number
  unique_children: number
}

export type HistoryStatistics = {
  total_attendances: number
  unique_children: number
  service_count: number
  status_counts: Record<AttendanceStatus, number>
  by_month: HistoryBreakdown[]
  by_service: HistoryBreakdown[]
  by_room: HistoryBreakdown[]
  by_age: HistoryBreakdown[]
}

export function buildHistoryReportUrl(
  filters: HistoryFilters,
  kind: 'statistics' | 'csv' | 'xlsx',
): string {
  const history = buildHistoryUrl(null, filters, 0)
  const params = new URLSearchParams(history.slice(history.indexOf('?') + 1))
  params.delete('limit')
  params.delete('offset')
  const path = kind === 'statistics' ? 'statistics' : 'export'
  if (kind !== 'statistics') params.set('format', kind)
  const query = params.toString()
  return `/api/admin/attendance-history/${path}${query ? `?${query}` : ''}`
}

export function historyDate(value: string): string {
  const [year, month, day] = value.slice(0, 10).split('-')
  return year && month && day ? `${day}/${month}/${year}` : value
}

// The service schedule is local wall time, not a UTC event instant.
export function historyServiceTime(value: string): string {
  const date = historyDate(value)
  const time = value.slice(11, 16)
  return time ? `${date} às ${time}` : date
}

const eventFormatter = new Intl.DateTimeFormat('pt-BR', {
  timeZone: 'America/Maceio',
  dateStyle: 'short',
  timeStyle: 'short',
})

export function historyEventTime(value: string | null): string {
  if (value === null) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : eventFormatter.format(date)
}

class HistoryRequestError extends Error {}

async function historyResponse(
  accessToken: string,
  url: string,
  signal: AbortSignal,
): Promise<Response> {
  const response = await fetch(url, {
    method: 'GET',
    headers: { Authorization: `Bearer ${accessToken}` },
    signal,
  })
  if (!response.ok) {
    const messages: Record<number, string> = {
      401: 'Sua sessão expirou. Entre novamente no sistema.',
      403: 'Você não tem permissão para esta consulta.',
      404: 'Registro não encontrado.',
      422: 'Confira os filtros informados.',
    }
    throw new HistoryRequestError(
      messages[response.status] ?? 'Não foi possível concluir a consulta.',
    )
  }
  return response
}

export async function historyGet<T>(
  accessToken: string,
  url: string,
  signal: AbortSignal,
): Promise<T> {
  const response = await historyResponse(accessToken, url, signal)
  return response.json() as Promise<T>
}

export async function historyDownload(
  accessToken: string,
  url: string,
  signal: AbortSignal,
): Promise<Blob> {
  const response = await historyResponse(accessToken, url, signal)
  return response.blob()
}

export function historyError(error: unknown, fallback: string): string {
  return error instanceof HistoryRequestError ? error.message : fallback
}
