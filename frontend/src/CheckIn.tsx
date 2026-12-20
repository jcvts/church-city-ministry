import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from 'react'
import FamilyManagement from './FamilyManagement'
import { displayBirthDate } from './displayFormat'
import ChildAvatar from './ChildAvatar'
import SessionClosureHistory from './SessionClosureHistory'
import RoomRedirectDialog, {
  isRoomRedirectOptions,
  type RoomDestination,
  type RoomRedirectOptions,
} from './RoomRedirectDialog'
import type { Service } from './ServiceSelection'
import type { Session } from './SessionSelection'

type Child = {
  id: string
  family_id: string
  full_name: string
  birth_date: string
}

type Attendance = {
  attendance_id: string
  child_id: string
  child_name: string
  room_id: string
  room_name: string
  checked_in_at: string
  checked_out_at: string | null
  pager_code: string | null
}

type Pager = {
  id: string
  code: string
  is_active: boolean
  is_available: boolean
  assigned_family_id: string | null
}

type PendingAttendance = {
  attendance_id: string
  child_id: string
  child_name: string
  family_id: string
  service_id: string
  service_name: string
  service_starts_at: string
  session_id: string
  room_name: string
  checked_in_at: string
}

type PendingPagerReturn = {
  assignment_id: string
  pager_id: string
  pager_code: string
  family_id: string
  service_id: string
  service_name: string
  assigned_at: string
  can_confirm_return: boolean
}

type PendingReport = {
  attendances: PendingAttendance[]
  pager_assignments: PendingPagerReturn[]
}

type RegularizedSession = {
  session_id: string
  service_name: string
  room_name: string
}

type PagerOptions = {
  pagerRequired: boolean
  pagers: Pager[]
}

type Guardian = {
  id: string
  full_name: string
  relationship: string | null
  authorized_pickup: boolean
  is_active: boolean
}

type ChildDetails = {
  guardians: Guardian[]
}

type CheckInProps = {
  accessToken: string
  userRole: 'admin' | 'volunteer'
  service: Service
  session: Session
  onBack: () => void
  onOpenSchedule: (sessionStatus: string) => void
}

type FamilyNavigation = {
  initialView: 'search' | 'create'
  initialQuery?: string
  initialFamilyId?: string
}

// Event timestamps are stored as naive UTC by the API; service schedules
// are local wall time and must not receive this conversion.
function formatEventTime(value: string): string {
  const utcValue = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : `${value}Z`
  return new Date(utcValue).toLocaleString('pt-BR', {
    dateStyle: 'short',
    timeStyle: 'short',
  })
}

async function readErrorDetail(response: Response): Promise<unknown> {
  const body: unknown = await response.json().catch(() => null)
  return body && typeof body === 'object' && 'detail' in body
    ? body.detail
    : null
}

function isPendingAttendanceConflict(detail: unknown): boolean {
  return (
    detail !== null &&
    typeof detail === 'object' &&
    'code' in detail &&
    detail.code === 'pending_attendance'
  )
}

export default function CheckIn({
  accessToken,
  userRole,
  service,
  session,
  onBack,
  onOpenSchedule,
}: CheckInProps) {
  const [search, setSearch] = useState('')
  const [children, setChildren] = useState<Child[]>([])
  const [attendances, setAttendances] = useState<Attendance[]>([])
  const [isLoadingAttendances, setIsLoadingAttendances] = useState(true)
  const [attendanceLoadFailed, setAttendanceLoadFailed] = useState(false)
  const [familyNavigation, setFamilyNavigation] =
    useState<FamilyNavigation | null>(null)
  const [selectedChild, setSelectedChild] = useState<Child | null>(null)
  const [roomRedirect, setRoomRedirect] = useState<
    (RoomRedirectOptions & { updated: boolean }) | null
  >(null)
  const checkInInFlight = useRef(false)
  const feedbackRef = useRef<HTMLParagraphElement>(null)
  const entryPanelRef = useRef<HTMLDivElement>(null)
  const checkoutPanelRef = useRef<HTMLDivElement>(null)
  const [pagerOptions, setPagerOptions] = useState<PagerOptions | null>(null)
  const [selectedPagerId, setSelectedPagerId] = useState('')
  const [pendingReport, setPendingReport] = useState<PendingReport | null>(null)
  const [pendingSelection, setPendingSelection] = useState<string[]>([])
  const [isLoadingPending, setIsLoadingPending] = useState(true)
  const [pendingLoadError, setPendingLoadError] = useState<string | null>(null)
  const [isUpdatingPending, setIsUpdatingPending] = useState(false)
  const [pendingActionError, setPendingActionError] = useState<string | null>(
    null,
  )
  const [recentlyRegularizedSessions, setRecentlyRegularizedSessions] =
    useState<RegularizedSession[]>([])
  const [isClosing, setIsClosing] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [isOpening, setIsOpening] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [sessionStatus, setSessionStatus] = useState(session.status)

  const [checkoutAttendance, setCheckoutAttendance] =
    useState<Attendance | null>(null)
  const [pickupGuardians, setPickupGuardians] = useState<Guardian[]>([])
  const [selectedGuardianId, setSelectedGuardianId] = useState('')
  const [isLoadingGuardians, setIsLoadingGuardians] = useState(false)
  const [isCheckingOut, setIsCheckingOut] = useState(false)
  const [checkoutError, setCheckoutError] = useState<string | null>(null)
  const [guardianLoadFailed, setGuardianLoadFailed] = useState(false)

  const entryPanelChildId = selectedChild?.id
  const checkoutPanelAttendanceId = checkoutAttendance?.attendance_id

  useEffect(() => {
    if (entryPanelChildId) {
      entryPanelRef.current?.focus({ preventScroll: true })
      entryPanelRef.current?.scrollIntoView({ block: 'nearest' })
    }
  }, [entryPanelChildId])

  useEffect(() => {
    if (checkoutPanelAttendanceId) {
      checkoutPanelRef.current?.focus({ preventScroll: true })
      checkoutPanelRef.current?.scrollIntoView({ block: 'nearest' })
    }
  }, [checkoutPanelAttendanceId])

  useEffect(() => {
    if (!roomRedirect && (error || notice)) {
      feedbackRef.current?.scrollIntoView({ block: 'nearest' })
    }
  }, [error, notice, roomRedirect])

  const headers = useMemo(
    () => ({
      Authorization: `Bearer ${accessToken}`,
    }),
    [accessToken],
  )

  const servicePath = `/api/services/${service.service_id}`

  const loadPending = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoadingPending(true)
      setPendingLoadError(null)
      try {
        const response = await fetch(`${servicePath}/pending-attendances`, {
          headers,
          signal: signal ?? null,
        })
        if (!response.ok) {
          throw new Error(
            'Não foi possível consultar as pendências anteriores.',
          )
        }

        const data: PendingReport = await response.json()
        if (!signal?.aborted) {
          setPendingReport(data)
          const activeIds = new Set(
            data.attendances.map((item) => item.attendance_id),
          )
          setPendingSelection((current) =>
            current.filter((id) => activeIds.has(id)),
          )
        }
        return data
      } catch {
        if (!signal?.aborted) {
          setPendingReport(null)
          setPendingLoadError(
            'Não foi possível consultar as pendências anteriores.',
          )
        }
        return null
      } finally {
        if (!signal?.aborted) setIsLoadingPending(false)
      }
    },
    [headers, servicePath],
  )

  useEffect(() => {
    const controller = new AbortController()
    void loadPending(controller.signal)
    return () => controller.abort()
  }, [loadPending])

  const loadAttendances = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoadingAttendances(true)
      try {
        const response = await fetch(`${servicePath}/attendances`, {
          headers,
          signal: signal ?? null,
        })
        if (!response.ok)
          throw new Error('Não foi possível carregar as presenças.')
        const data: Attendance[] = await response.json()
        if (!signal?.aborted) {
          setAttendances(data.filter((item) => item.checked_out_at === null))
          setAttendanceLoadFailed(false)
        }
      } catch (err) {
        if (!signal?.aborted) setAttendanceLoadFailed(true)
        throw err
      } finally {
        if (!signal?.aborted) setIsLoadingAttendances(false)
      }
    },
    [headers, servicePath],
  )

  useEffect(() => {
    const controller = new AbortController()
    void loadAttendances(controller.signal).catch(() => {
      // The panel shows the failure and a retry action.
    })
    return () => controller.abort()
  }, [loadAttendances])

  async function searchChildren(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (operationBusy || selectedChild || checkoutAttendance) return

    if (!search.trim()) {
      setChildren([])
      return
    }

    setIsLoading(true)
    setError(null)
    setNotice(null)

    try {
      const response = await fetch(
        `/api/children?name=${encodeURIComponent(search.trim())}`,
        { headers },
      )

      if (!response.ok) {
        throw new Error('Não foi possível pesquisar as crianças.')
      }

      const data: Child[] = await response.json()
      setChildren(data)

      if (data.length === 0) {
        setNotice('Nenhuma criança encontrada. Você pode cadastrá-la agora.')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro na pesquisa.')
    } finally {
      setIsLoading(false)
    }
  }

  async function loadPagerOptions(child: Child) {
    setPagerOptions(null)
    setSelectedPagerId('')
    try {
      const [settingsResponse, pagersResponse] = await Promise.all([
        fetch('/api/settings', { headers }),
        fetch(`${servicePath}/pagers`, { headers }),
      ])

      if (!settingsResponse.ok || !pagersResponse.ok) {
        throw new Error(
          'Não foi possível consultar a configuração e os pagers.',
        )
      }

      const settings: { pager_required: boolean } =
        await settingsResponse.json()
      const pagers: Pager[] = await pagersResponse.json()
      setPagerOptions({ pagerRequired: settings.pager_required, pagers })
      const assigned = pagers.find(
        (pager) => pager.assigned_family_id === child.family_id,
      )
      if (assigned) setSelectedPagerId(assigned.id)
    } catch {
      setError('Não foi possível carregar os pagers. Tente novamente.')
    }
  }

  async function startCheckIn(child: Child) {
    setRoomRedirect(null)
    setSelectedChild(child)
    setIsLoading(true)
    setError(null)
    setNotice(null)
    try {
      await loadPagerOptions(child)
    } finally {
      setIsLoading(false)
    }
  }

  function cancelCheckIn() {
    setRoomRedirect(null)
    setSelectedChild(null)
    setPagerOptions(null)
    setSelectedPagerId('')
    setError(null)
  }

  function performCheckIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!roomRedirect) void submitCheckIn()
  }

  async function submitCheckIn(destination?: RoomDestination) {
    if (
      !selectedChild ||
      !pagerOptions ||
      !canSubmitCheckIn ||
      checkInInFlight.current
    )
      return
    if (
      destination &&
      !roomRedirect?.destinations.some(
        (item) => item.session_id === destination.session_id,
      )
    )
      return

    const child = selectedChild
    checkInInFlight.current = true
    setIsLoading(true)
    setError(null)
    setNotice(null)

    try {
      const response = await fetch('/api/check-ins', {
        method: 'POST',
        headers: {
          ...headers,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          child_id: child.id,
          session_id: session.session_id,
          occurred_at: new Date().toISOString(),
          pager_id: familyPager?.id || selectedPagerId || null,
          suggest_room_redirect: true,
          redirect_session_id: destination?.session_id ?? null,
        }),
      })

      if (!response.ok) {
        const detail = await readErrorDetail(response)
        if (response.status === 422 && isRoomRedirectOptions(detail)) {
          setRoomRedirect({ ...detail, updated: destination !== undefined })
          return
        }
        setRoomRedirect(null)
        if (response.status === 409 && isPendingAttendanceConflict(detail)) {
          await loadPending()
          setError(
            'Há uma presença pendente de um culto anterior. Regularize-a antes de confirmar a entrada.',
          )
          return
        }

        const messages: Record<string, string> = {
          'Child already checked in':
            'Esta criança já está presente em uma sala.',
          'Session is not open': 'A sessão não está aberta.',
          'Child is inactive': 'Esta criança está inativa.',
          'Family is inactive': 'A família está inativa.',
          'Child age is out of range':
            'A idade da criança não corresponde a esta sala.',
          'Room redirect is no longer applicable':
            'A faixa etária da sala mudou. Confira os dados e tente novamente.',
          'Pager is required': 'A seleção de um pager é obrigatória.',
          'Pager not found': 'O pager selecionado não foi encontrado.',
          'Pager is inactive': 'Este pager está inativo.',
          'Pager already assigned':
            'Este pager já está atribuído ou a família possui outro pager.',
          'Child not found': 'A criança não foi encontrada.',
          'Session not found': 'A sessão não foi encontrada.',
        }
        const message =
          typeof detail === 'string' ? messages[detail] : undefined

        if (
          typeof detail === 'string' &&
          [
            'Pager is required',
            'Pager not found',
            'Pager is inactive',
            'Pager already assigned',
          ].includes(detail)
        ) {
          await loadPagerOptions(child)
        }
        if (detail === 'Child already checked in') {
          await loadAttendances().catch(() => undefined)
        }
        throw new Error(
          message ??
            (response.status === 401
              ? 'Sua sessão expirou. Entre novamente no sistema.'
              : 'Não foi possível registrar a entrada.'),
        )
      }

      // The POST succeeded. Do not treat a refresh failure as a failed check-in.
      setRoomRedirect(null)
      setSelectedChild(null)
      setPagerOptions(null)
      setSelectedPagerId('')
      setSearch('')
      setChildren([])
      setNotice(
        destination
          ? `${child.full_name}: entrada registrada em ${destination.name}. Encaminhe a criança para essa sala.`
          : `${child.full_name} entrou na sala com sucesso!`,
      )

      try {
        await loadAttendances()
      } catch {
        setError(
          'A entrada foi registrada, mas não foi possível atualizar a lista de presenças.',
        )
      }
    } catch (err) {
      setRoomRedirect(null)
      setError(
        err instanceof Error ? err.message : 'Erro ao registrar a entrada.',
      )
    } finally {
      checkInInFlight.current = false
      setIsLoading(false)
    }
  }

  async function regularizeAttendances(ids: string[]) {
    if (!pendingReport || operationBusy || isLoadingPending) return
    const requested = new Set(ids)
    const items = pendingReport.attendances.filter((item) =>
      requested.has(item.attendance_id),
    )
    if (items.length === 0 || items.length !== requested.size) return

    const names = items
      .map(
        (item) =>
          `${item.child_name} — ${item.service_name} (${item.room_name}), ${formatEventTime(item.checked_in_at)}`,
      )
      .join('\n')
    if (
      !window.confirm(
        `Confirme somente se verificou que todas as crianças abaixo já deixaram a recepção anterior.\n\n${names}\n\nA regularização não registra uma retirada nem libera pagers. Confirmar?`,
      )
    )
      return

    setIsUpdatingPending(true)
    setPendingActionError(null)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${servicePath}/regularize-attendances`, {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          attendance_ids: items.map((item) => item.attendance_id),
          confirmed: true,
        }),
      })

      if (!response.ok) {
        if (response.status === 409) {
          await loadPending()
          throw new Error(
            'As pendências mudaram. Confira a lista antes de tentar novamente.',
          )
        }
        throw new Error(
          response.status === 401
            ? 'Sua sessão expirou. Entre novamente no sistema.'
            : 'Não foi possível regularizar as presenças.',
        )
      }

      setRecentlyRegularizedSessions((current) => {
        const sessions = new Map(current.map((item) => [item.session_id, item]))
        for (const item of items) {
          sessions.set(item.session_id, {
            session_id: item.session_id,
            room_name: item.room_name,
            service_name: item.service_name,
          })
        }
        return [...sessions.values()]
      })
      setPendingSelection((current) =>
        current.filter((id) => !requested.has(id)),
      )
      setNotice(
        items.length === 1
          ? 'Presença anterior regularizada.'
          : 'Presenças anteriores regularizadas.',
      )
      await loadPending()
    } catch (err) {
      setPendingActionError(
        err instanceof Error ? err.message : 'Erro ao regularizar presenças.',
      )
    } finally {
      setIsUpdatingPending(false)
    }
  }

  async function confirmPagerReturn(pager: PendingPagerReturn) {
    if (operationBusy || isLoadingPending || !pager.can_confirm_return) return
    if (
      !window.confirm(
        `Confirme somente se o pager ${pager.pager_code} foi devolvido fisicamente. Liberar este pager?`,
      )
    )
      return

    setIsUpdatingPending(true)
    setPendingActionError(null)
    setNotice(null)
    try {
      const response = await fetch(
        `${servicePath}/pending-pagers/${pager.assignment_id}/confirm-return`,
        {
          method: 'POST',
          headers: { ...headers, 'Content-Type': 'application/json' },
          body: JSON.stringify({ confirmed: true }),
        },
      )
      if (!response.ok) {
        if (response.status === 409) {
          await loadPending()
          throw new Error(
            'A devolução não pôde ser confirmada. Confira as pendências atualizadas.',
          )
        }
        throw new Error(
          response.status === 401
            ? 'Sua sessão expirou. Entre novamente no sistema.'
            : 'Não foi possível confirmar a devolução do pager.',
        )
      }

      setNotice(`Pager ${pager.pager_code} devolvido e liberado.`)
      await loadPending()
      if (selectedChild) await loadPagerOptions(selectedChild)
    } catch (err) {
      setPendingActionError(
        err instanceof Error ? err.message : 'Erro ao confirmar devolução.',
      )
    } finally {
      setIsUpdatingPending(false)
    }
  }

  async function closeSession(targetSessionId: string, roomName: string) {
    if (operationBusy || checkoutAttendance || selectedChild) return
    if (
      !window.confirm(
        `Encerrar a sessão de ${roomName}? Confirme somente após verificar que nenhuma criança permanece sob os cuidados da sala.`,
      )
    )
      return

    setIsClosing(true)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`/api/sessions/${targetSessionId}/close`, {
        method: 'POST',
        headers,
      })
      if (!response.ok) {
        const detail = await readErrorDetail(response)
        if (detail === 'Session has active attendances') {
          await loadAttendances().catch(() => undefined)
          await loadPending()
          throw new Error(
            'Não é possível encerrar uma sessão com crianças presentes ou pendentes.',
          )
        }
        throw new Error(
          detail === 'Invalid session status transition'
            ? 'Não é possível encerrar esta sessão no estado atual.'
            : 'Não foi possível encerrar a sessão.',
        )
      }

      if (targetSessionId === session.session_id) setSessionStatus('closed')
      setRecentlyRegularizedSessions((current) =>
        current.filter((item) => item.session_id !== targetSessionId),
      )
      setNotice(`Sessão de ${roomName} encerrada.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao encerrar sessão.')
    } finally {
      setIsClosing(false)
    }
  }

  async function startCheckOut(attendance: Attendance) {
    if (operationBusy || selectedChild) return

    setCheckoutAttendance(attendance)
    setPickupGuardians([])
    setSelectedGuardianId('')
    setCheckoutError(null)
    setGuardianLoadFailed(false)
    setIsLoadingGuardians(true)

    try {
      const response = await fetch(`/api/children/${attendance.child_id}`, {
        headers,
      })

      const data: ChildDetails & { detail?: string } = await response
        .json()
        .catch(() => ({ guardians: [] }))

      if (!response.ok) {
        if (response.status === 404) {
          throw new Error('Não foi possível localizar os dados desta criança.')
        }

        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Não foi possível carregar os responsáveis.',
        )
      }

      const authorizedGuardians = (data.guardians ?? []).filter(
        (guardian) => guardian.is_active && guardian.authorized_pickup,
      )

      setPickupGuardians(authorizedGuardians)

      if (authorizedGuardians.length === 0) {
        setCheckoutError(
          'Esta criança não possui responsáveis ativos autorizados para retirada.',
        )
      } else if (authorizedGuardians.length === 1) {
        const [onlyGuardian] = authorizedGuardians
        if (onlyGuardian) {
          setSelectedGuardianId(onlyGuardian.id)
        }
      }
    } catch (err) {
      setGuardianLoadFailed(true)
      setCheckoutError(
        err instanceof Error
          ? err.message
          : 'Não foi possível carregar os responsáveis.',
      )
    } finally {
      setIsLoadingGuardians(false)
    }
  }

  function cancelCheckOut() {
    if (isCheckingOut) return

    setCheckoutAttendance(null)
    setPickupGuardians([])
    setSelectedGuardianId('')
    setCheckoutError(null)
    setGuardianLoadFailed(false)
  }

  async function performCheckOut(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!checkoutAttendance || !selectedGuardianId || operationBusy) return

    setIsCheckingOut(true)
    setCheckoutError(null)

    try {
      const response = await fetch('/api/check-outs', {
        method: 'POST',
        headers: {
          ...headers,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          attendance_id: checkoutAttendance.attendance_id,
          guardian_id: selectedGuardianId,
          occurred_at: new Date().toISOString(),
        }),
      })

      if (!response.ok) {
        const data = await response.json().catch(() => null)
        const messages: Record<string, string> = {
          'Guardian is not authorized to pick up this child':
            'Este responsável não está autorizado a retirar esta criança.',
          'Attendance not found': 'O registro de presença não foi encontrado.',
          'Attendance already checked out':
            'Esta criança já teve a saída registrada.',
          'Check-out cannot occur before check-in':
            'O horário de saída não pode ser anterior ao horário de entrada.',
          'Check-out cannot occur before pager assignment':
            'O horário de saída não pode ser anterior à atribuição do pager.',
        }

        const detail = typeof data?.detail === 'string' ? data.detail : ''
        const fallbackMessages: Record<number, string> = {
          403: 'Este responsável não está autorizado a retirar esta criança.',
          404: 'O registro de presença não foi encontrado.',
          409: 'A saída não pôde ser registrada porque a presença já foi encerrada ou existe um conflito.',
          422: 'O horário informado para a saída é inválido.',
        }

        throw new Error(
          messages[detail] ??
            fallbackMessages[response.status] ??
            'Não foi possível registrar a saída.',
        )
      }

      const childName = checkoutAttendance.child_name
      const attendanceId = checkoutAttendance.attendance_id

      setAttendances((current) =>
        current.filter((item) => item.attendance_id !== attendanceId),
      )
      setCheckoutAttendance(null)
      setPickupGuardians([])
      setSelectedGuardianId('')
      setNotice(`${childName} saiu da sala com sucesso!`)

      try {
        await loadAttendances()
      } catch {
        setError(
          'A saída foi registrada, mas não foi possível atualizar a lista de presenças.',
        )
      }
    } catch (err) {
      setCheckoutError(
        err instanceof Error ? err.message : 'Erro ao registrar a saída.',
      )
    } finally {
      setIsCheckingOut(false)
    }
  }

  async function reopenSession(reason: string): Promise<boolean> {
    if (operationBusy || sessionStatus !== 'closed' || !reason.trim())
      return false

    setIsOpening(true)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(
        `/api/sessions/${session.session_id}/reopen`,
        {
          method: 'POST',
          headers: { ...headers, 'Content-Type': 'application/json' },
          body: JSON.stringify({ reason: reason.trim() }),
        },
      )
      if (!response.ok) {
        const detail = await readErrorDetail(response)
        const message =
          response.status === 401
            ? 'Sua sessão de acesso expirou. Entre novamente.'
            : detail === "Only today's sessions can be reopened"
              ? 'Somente sessões do dia podem ser reabertas.'
              : detail === 'Service is cancelled'
                ? 'Este culto foi cancelado.'
                : detail === 'Invalid session status transition'
                  ? 'A sessão mudou de estado. Volte à lista de salas e entre novamente.'
                  : response.status === 422
                    ? 'Informe um motivo válido para a reabertura.'
                    : 'Não foi possível reabrir a sessão.'
        throw new Error(message)
      }

      setSessionStatus('open')
      setNotice('Sessão reaberta. As entradas estão liberadas.')
      await Promise.all([
        loadPending(),
        loadAttendances().catch(() => undefined),
      ])
      return true
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao reabrir a sessão.')
      return false
    } finally {
      setIsOpening(false)
    }
  }

  async function openSession() {
    setIsOpening(true)
    setError(null)

    try {
      const response = await fetch(`/api/sessions/${session.session_id}/open`, {
        method: 'POST',
        headers,
      })

      if (!response.ok) {
        throw new Error('Não foi possível abrir a sessão.')
      }

      setSessionStatus('open')
      setNotice('Sessão aberta! As entradas estão liberadas.')
      await loadPending()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao abrir a sessão.')
    } finally {
      setIsOpening(false)
    }
  }

  const alreadyPresent = new Set(attendances.map((item) => item.child_id))
  const roomAttendances = attendances.filter(
    (item) => item.room_id === session.room_id,
  )
  const selectedChildPending =
    pendingReport?.attendances.filter(
      (item) => item.child_id === selectedChild?.id,
    ) ?? []
  const familyPager =
    selectedChild && pagerOptions
      ? pagerOptions.pagers.find(
          (pager) => pager.assigned_family_id === selectedChild.family_id,
        )
      : undefined
  const availablePagers =
    pagerOptions?.pagers.filter(
      (pager) => pager.is_active && pager.is_available,
    ) ?? []
  const selectedPendingIds = (pendingReport?.attendances ?? [])
    .filter((item) => pendingSelection.includes(item.attendance_id))
    .map((item) => item.attendance_id)
  const readyToCloseSessions = pendingReport
    ? recentlyRegularizedSessions.filter(
        (session) =>
          !pendingReport.attendances.some(
            (item) => item.session_id === session.session_id,
          ),
      )
    : []
  const operationBusy =
    isLoading ||
    isLoadingAttendances ||
    isOpening ||
    isClosing ||
    isLoadingGuardians ||
    isCheckingOut ||
    isUpdatingPending
  const hasValidPager = familyPager
    ? familyPager.is_active
    : selectedPagerId
      ? availablePagers.some((pager) => pager.id === selectedPagerId)
      : pagerOptions?.pagerRequired === false
  const canSubmitCheckIn =
    selectedChild !== null &&
    pagerOptions !== null &&
    sessionStatus === 'open' &&
    !alreadyPresent.has(selectedChild.id) &&
    !operationBusy &&
    !isLoadingPending &&
    pendingReport !== null &&
    selectedChildPending.length === 0 &&
    hasValidPager

  function togglePendingSelection(attendanceId: string) {
    setPendingSelection((current) =>
      current.includes(attendanceId)
        ? current.filter((id) => id !== attendanceId)
        : [...current, attendanceId],
    )
  }

  function returnFromFamilies(child?: Child) {
    setFamilyNavigation(null)
    setChildren(child ? [child] : [])
    setError(null)
    setNotice(null)
    void loadPending()
    void loadAttendances().catch(() => undefined)
    if (child) {
      setSearch(child.full_name)
      if (alreadyPresent.has(child.id)) {
        setNotice(`${child.full_name} já está presente neste culto.`)
      } else {
        void startCheckIn(child)
        setNotice('Confirme a entrada da criança abaixo.')
      }
    }
  }

  if (familyNavigation) {
    return (
      <FamilyManagement
        accessToken={accessToken}
        userRole={userRole}
        initialView={familyNavigation.initialView}
        initialQuery={familyNavigation.initialQuery ?? ''}
        {...(familyNavigation.initialFamilyId
          ? { initialFamilyId: familyNavigation.initialFamilyId }
          : {})}
        onBack={() => returnFromFamilies()}
        {...(sessionStatus === 'open'
          ? { onSelectChild: (child: Child) => returnFromFamilies(child) }
          : {})}
      />
    )
  }

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <div className="services-header-actions">
          <button
            type="button"
            disabled={
              operationBusy ||
              selectedChild !== null ||
              checkoutAttendance !== null
            }
            onClick={() => setFamilyNavigation({ initialView: 'search' })}
          >
            Famílias
          </button>
          <button
            type="button"
            disabled={
              operationBusy ||
              selectedChild !== null ||
              checkoutAttendance !== null
            }
            onClick={() => onOpenSchedule(sessionStatus)}
          >
            Escala
          </button>
          <button type="button" onClick={onBack} disabled={operationBusy}>
            Voltar às sessões
          </button>
        </div>
      </header>

      <section className="services-content checkin-content">
        <div className="sessions-heading reception-session-heading">
          <p className="sessions-eyebrow">RECEPÇÃO KIDS</p>
          <h1>{session.name}</h1>
          <p>
            {service.name} · {session.min_age_years}–{session.max_age_years}{' '}
            anos
          </p>
          <p className={`session-status status-${sessionStatus}`}>
            {sessionStatus === 'open'
              ? 'Sessão aberta'
              : sessionStatus === 'closed'
                ? 'Sessão encerrada'
                : sessionStatus === 'cancelled'
                  ? 'Sessão cancelada'
                  : 'Sessão agendada'}
          </p>
        </div>

        {sessionStatus === 'scheduled' && (
          <div className="checkin-panel">
            <h2>Preparar recepção</h2>
            <p>Abra a sessão para começar a receber as crianças.</p>
            <button
              className="login-button"
              type="button"
              onClick={openSession}
              disabled={operationBusy || isLoadingPending}
            >
              {isOpening ? 'Abrindo...' : 'Abrir sessão'}
            </button>
          </div>
        )}

        <SessionClosureHistory
          key={`${session.session_id}-${sessionStatus}`}
          accessToken={accessToken}
          sessionId={session.session_id}
          sessionStatus={sessionStatus}
          busy={operationBusy}
          onReopen={reopenSession}
        />

        {error && (
          <p ref={feedbackRef} role="alert" className="checkin-feedback-error">
            {error}
          </p>
        )}
        {notice && (
          <p
            ref={error ? undefined : feedbackRef}
            role="status"
            className="checkin-notice"
          >
            {notice}
          </p>
        )}
        {roomRedirect && selectedChild && (
          <RoomRedirectDialog
            childName={selectedChild.full_name}
            sourceName={session.name}
            sourceAgeRange={`${session.min_age_years}–${session.max_age_years} anos`}
            options={roomRedirect}
            isBusy={isLoading}
            optionsChanged={roomRedirect.updated}
            canConfirm={canSubmitCheckIn}
            onConfirm={(destination) => void submitCheckIn(destination)}
            onCancel={cancelCheckIn}
          />
        )}

        {(isLoadingPending ||
          pendingLoadError ||
          pendingActionError ||
          (pendingReport &&
            (pendingReport.attendances.length > 0 ||
              pendingReport.pager_assignments.length > 0 ||
              readyToCloseSessions.length > 0))) && (
          <section className="checkin-panel" aria-labelledby="pending-title">
            <h2 id="pending-title">Pendências de cultos anteriores</h2>
            {isLoadingPending && <p role="status">Consultando pendências...</p>}
            {pendingReport && !isLoadingPending && (
              <button
                type="button"
                className="secondary-button"
                disabled={operationBusy || checkoutAttendance !== null}
                onClick={() => {
                  setPendingActionError(null)
                  void loadPending()
                }}
              >
                Atualizar pendências
              </button>
            )}
            {pendingLoadError && (
              <>
                <p role="alert" className="login-error">
                  {pendingLoadError}
                </p>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={operationBusy || isLoadingPending}
                  onClick={() => void loadPending()}
                >
                  Tentar novamente
                </button>
              </>
            )}
            {pendingActionError && (
              <p role="alert" className="login-error">
                {pendingActionError}
              </p>
            )}
            {pendingReport && pendingReport.attendances.length > 0 && (
              <>
                <p role="status">
                  {pendingReport.attendances.length} presença(s) anterior(es)
                  sem saída registrada. Regularize somente após verificar que as
                  crianças já deixaram a recepção.
                </p>
                <div className="checkin-child-list">
                  {pendingReport.attendances.map((item) => (
                    <div className="checkin-child" key={item.attendance_id}>
                      <div>
                        <label>
                          <input
                            type="checkbox"
                            checked={pendingSelection.includes(
                              item.attendance_id,
                            )}
                            disabled={
                              operationBusy ||
                              isLoadingPending ||
                              checkoutAttendance !== null
                            }
                            onChange={() =>
                              togglePendingSelection(item.attendance_id)
                            }
                          />{' '}
                          {item.child_name}
                        </label>
                        <span>
                          {item.service_name} · {item.room_name}
                        </span>
                        <span>
                          Entrada: {formatEventTime(item.checked_in_at)}
                        </span>
                      </div>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={
                          operationBusy ||
                          isLoadingPending ||
                          checkoutAttendance !== null
                        }
                        onClick={() =>
                          void regularizeAttendances([item.attendance_id])
                        }
                      >
                        Regularizar
                      </button>
                    </div>
                  ))}
                </div>
                <div className="service-form-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={
                      operationBusy ||
                      isLoadingPending ||
                      checkoutAttendance !== null
                    }
                    onClick={() =>
                      setPendingSelection(
                        selectedPendingIds.length ===
                          pendingReport.attendances.length
                          ? []
                          : pendingReport.attendances.map(
                              (item) => item.attendance_id,
                            ),
                      )
                    }
                  >
                    {selectedPendingIds.length ===
                    pendingReport.attendances.length
                      ? 'Desmarcar todas'
                      : 'Selecionar todas'}
                  </button>
                  <button
                    type="button"
                    className="login-button"
                    disabled={
                      operationBusy ||
                      isLoadingPending ||
                      checkoutAttendance !== null ||
                      selectedPendingIds.length === 0
                    }
                    onClick={() =>
                      void regularizeAttendances(selectedPendingIds)
                    }
                  >
                    Regularizar selecionadas ({selectedPendingIds.length})
                  </button>
                </div>
              </>
            )}
            {pendingReport && pendingReport.pager_assignments.length > 0 && (
              <>
                <h3>Pagers de cultos anteriores</h3>
                <p>
                  A regularização de presenças não libera o pager. Confirme sua
                  devolução física.
                </p>
                <div className="checkin-child-list">
                  {pendingReport.pager_assignments.map((pager) => (
                    <div className="checkin-child" key={pager.assignment_id}>
                      <div>
                        <strong>Pager {pager.pager_code}</strong>
                        <span>
                          {pager.service_name} · Atribuição:{' '}
                          {formatEventTime(pager.assigned_at)}
                        </span>
                        <span>
                          {pager.can_confirm_return
                            ? 'Aguardando confirmação da devolução'
                            : 'Ainda há presenças pendentes da família'}
                        </span>
                      </div>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={
                          operationBusy ||
                          isLoadingPending ||
                          checkoutAttendance !== null ||
                          !pager.can_confirm_return
                        }
                        onClick={() => void confirmPagerReturn(pager)}
                      >
                        Confirmar devolução
                      </button>
                    </div>
                  ))}
                </div>
              </>
            )}
            {readyToCloseSessions.length > 0 && (
              <>
                <h3>Sessões anteriores sem pendências</h3>
                {readyToCloseSessions.map((item) => (
                  <div className="checkin-child" key={item.session_id}>
                    <div>
                      <strong>{item.room_name}</strong>
                      <span>{item.service_name}</span>
                    </div>
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={
                        operationBusy ||
                        isLoadingPending ||
                        selectedChild !== null ||
                        checkoutAttendance !== null
                      }
                      onClick={() =>
                        void closeSession(item.session_id, item.room_name)
                      }
                    >
                      Encerrar sessão
                    </button>
                  </div>
                ))}
              </>
            )}
          </section>
        )}

        {checkoutAttendance && (
          <div
            className="checkin-panel reception-checkout-panel"
            role="region"
            aria-labelledby="checkout-title"
            ref={checkoutPanelRef}
            tabIndex={-1}
          >
            <h2 id="checkout-title">Registrar saída</h2>
            <p className="child-photo-identity">
              <ChildAvatar
                childId={checkoutAttendance.child_id}
                name={checkoutAttendance.child_name}
                accessToken={accessToken}
                large
              />
              Quem está retirando {checkoutAttendance.child_name}?
            </p>

            {isLoadingGuardians && (
              <p role="status">Carregando responsáveis autorizados...</p>
            )}

            {!isLoadingGuardians && pickupGuardians.length > 0 && (
              <form className="service-form" onSubmit={performCheckOut}>
                <div className="form-field">
                  <label htmlFor="checkout-guardian">Responsável</label>
                  <select
                    id="checkout-guardian"
                    value={selectedGuardianId}
                    onChange={(event) =>
                      setSelectedGuardianId(event.target.value)
                    }
                    required
                    disabled={isCheckingOut}
                  >
                    <option value="">Selecione quem está retirando</option>
                    {pickupGuardians.map((guardian) => (
                      <option key={guardian.id} value={guardian.id}>
                        {guardian.full_name}
                        {guardian.relationship
                          ? ` — ${guardian.relationship}`
                          : ''}
                      </option>
                    ))}
                  </select>
                </div>

                {checkoutError && (
                  <p role="alert" className="login-error">
                    {checkoutError}
                  </p>
                )}

                <div className="service-form-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={cancelCheckOut}
                    disabled={isCheckingOut}
                  >
                    Cancelar
                  </button>
                  <button
                    type="submit"
                    className="login-button"
                    disabled={isCheckingOut || !selectedGuardianId}
                  >
                    {isCheckingOut
                      ? 'Registrando saída...'
                      : 'Confirmar retirada'}
                  </button>
                </div>
              </form>
            )}

            {!isLoadingGuardians && pickupGuardians.length === 0 && (
              <>
                {checkoutError && (
                  <p role="alert" className="login-error">
                    {checkoutError}
                  </p>
                )}

                {guardianLoadFailed ? (
                  <div className="service-form-actions">
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => void startCheckOut(checkoutAttendance!)}
                    >
                      Tentar novamente
                    </button>

                    <button
                      type="button"
                      className="secondary-button"
                      onClick={cancelCheckOut}
                    >
                      Fechar
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={cancelCheckOut}
                  >
                    Fechar
                  </button>
                )}
              </>
            )}
          </div>
        )}

        {sessionStatus === 'open' && (
          <div className="reception-workspace">
            <div className="checkin-panel reception-entry-panel">
              <h2>Registrar entrada</h2>
              <p>Pesquise pelo nome da criança para registrar a entrada.</p>

              <form className="checkin-search" onSubmit={searchChildren}>
                <div className="form-field">
                  <label htmlFor="child-search">Nome da criança</label>
                  <input
                    id="child-search"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder="Digite o nome..."
                  />
                </div>
                <button
                  className="login-button"
                  type="submit"
                  disabled={
                    operationBusy ||
                    selectedChild !== null ||
                    checkoutAttendance !== null
                  }
                >
                  Pesquisar
                </button>
              </form>

              {children.length > 0 && (
                <div className="checkin-child-list">
                  {children.map((child) => (
                    <div className="checkin-child" key={child.id}>
                      <div>
                        <div className="child-photo-identity">
                          <ChildAvatar
                            childId={child.id}
                            name={child.full_name}
                            accessToken={accessToken}
                          />
                          <strong>{child.full_name}</strong>
                        </div>
                        <span>
                          Nascimento:{' '}
                          {displayBirthDate(
                            child.birth_date,
                            service.starts_at.slice(0, 10),
                            'Idade no culto',
                          )}
                        </span>
                        {alreadyPresent.has(child.id) && (
                          <span className="checkin-present">
                            Já está presente
                          </span>
                        )}
                      </div>
                      <div className="family-actions">
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={
                            operationBusy ||
                            selectedChild !== null ||
                            checkoutAttendance !== null
                          }
                          onClick={() =>
                            setFamilyNavigation({
                              initialView: 'search',
                              initialFamilyId: child.family_id,
                            })
                          }
                        >
                          Ver família
                        </button>
                        <button
                          type="button"
                          className="login-button"
                          disabled={
                            operationBusy ||
                            selectedChild !== null ||
                            checkoutAttendance !== null ||
                            alreadyPresent.has(child.id)
                          }
                          onClick={() => void startCheckIn(child)}
                        >
                          Registrar entrada
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {selectedChild && (
                <div
                  className="checkin-panel reception-confirm-panel"
                  aria-labelledby="entry-confirm-title"
                  ref={entryPanelRef}
                  tabIndex={-1}
                >
                  <h3 id="entry-confirm-title" className="child-photo-identity">
                    <ChildAvatar
                      childId={selectedChild.id}
                      name={selectedChild.full_name}
                      accessToken={accessToken}
                      large
                    />
                    Confirmar entrada — {selectedChild.full_name}
                  </h3>
                  {pendingLoadError && (
                    <p role="alert">
                      Atualize as pendências anteriores antes de confirmar a
                      entrada.
                    </p>
                  )}
                  {selectedChildPending.length > 0 && (
                    <>
                      <p role="alert">
                        Esta criança tem presença pendente de culto anterior.
                        Confirme a regularização antes de registrar a nova
                        entrada.
                      </p>
                      {selectedChildPending.map((item) => (
                        <p key={item.attendance_id}>
                          {item.service_name} · {item.room_name} ·{' '}
                          {formatEventTime(item.checked_in_at)}
                        </p>
                      ))}
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={operationBusy || isLoadingPending}
                        onClick={() =>
                          void regularizeAttendances(
                            selectedChildPending.map(
                              (item) => item.attendance_id,
                            ),
                          )
                        }
                      >
                        Regularizar e continuar
                      </button>
                    </>
                  )}
                  {!pagerOptions &&
                    (isLoading ? (
                      <p role="status">Consultando pagers...</p>
                    ) : (
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={operationBusy}
                        onClick={() => void startCheckIn(selectedChild)}
                      >
                        Tentar carregar pagers novamente
                      </button>
                    ))}
                  <form className="service-form" onSubmit={performCheckIn}>
                    {pagerOptions &&
                      (familyPager ? (
                        familyPager.is_active ? (
                          <p>
                            Pager da família:{' '}
                            <strong>{familyPager.code}</strong>. O mesmo pager
                            será utilizado.
                          </p>
                        ) : (
                          <p role="alert" className="login-error">
                            O pager da família está inativo. Consulte o
                            administrador.
                          </p>
                        )
                      ) : (
                        <div className="form-field">
                          <label htmlFor="checkin-pager">
                            Pager (
                            {pagerOptions.pagerRequired
                              ? 'obrigatório'
                              : 'opcional'}
                            )
                          </label>
                          <select
                            id="checkin-pager"
                            value={selectedPagerId}
                            disabled={operationBusy}
                            required={pagerOptions.pagerRequired}
                            onChange={(event) =>
                              setSelectedPagerId(event.target.value)
                            }
                          >
                            <option value="">
                              {pagerOptions.pagerRequired
                                ? 'Selecione um pager'
                                : 'Sem pager'}
                            </option>
                            {availablePagers.map((pager) => (
                              <option value={pager.id} key={pager.id}>
                                {pager.code}
                              </option>
                            ))}
                          </select>
                          {availablePagers.length === 0 && (
                            <p
                              role={
                                pagerOptions.pagerRequired ? 'alert' : 'status'
                              }
                            >
                              {pagerOptions.pagerRequired
                                ? 'Não há pagers disponíveis. Confira as devoluções ou solicite ao administrador que configure os pagers.'
                                : 'Nenhum pager disponível. É possível registrar a entrada sem pager.'}
                            </p>
                          )}
                        </div>
                      ))}
                    <div className="service-form-actions">
                      {pagerOptions && (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={operationBusy}
                          onClick={() => void startCheckIn(selectedChild)}
                        >
                          Atualizar pagers
                        </button>
                      )}
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={operationBusy}
                        onClick={cancelCheckIn}
                      >
                        Cancelar entrada
                      </button>
                      <button
                        type="submit"
                        className="login-button"
                        disabled={!canSubmitCheckIn || roomRedirect !== null}
                      >
                        Confirmar entrada
                      </button>
                    </div>
                  </form>
                </div>
              )}

              <div className="checkin-register-link family-register-actions">
                <p>Criança nova no ministério?</p>
                <div className="family-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={
                      operationBusy ||
                      selectedChild !== null ||
                      checkoutAttendance !== null
                    }
                    onClick={() =>
                      setFamilyNavigation({ initialView: 'search' })
                    }
                  >
                    Vincular a família cadastrada
                  </button>
                  <button
                    type="button"
                    className="login-button family-primary"
                    disabled={
                      operationBusy ||
                      selectedChild !== null ||
                      checkoutAttendance !== null
                    }
                    onClick={() =>
                      setFamilyNavigation({
                        initialView: 'create',
                        initialQuery: search.trim(),
                      })
                    }
                  >
                    + Cadastrar nova família
                  </button>
                </div>
              </div>
            </div>

            <div className="checkin-panel reception-attendance-panel">
              <div className="reception-panel-heading">
                <h2>Crianças presentes</h2>
                {!isLoadingAttendances && (
                  <span
                    className={`reception-count${attendanceLoadFailed ? ' reception-count-stale' : ''}`}
                  >
                    <strong>{roomAttendances.length}</strong> na última consulta
                  </span>
                )}
              </div>
              {attendanceLoadFailed && (
                <p role="alert" className="login-error">
                  Não foi possível atualizar as presenças. A lista pode estar
                  desatualizada.
                </p>
              )}
              {isLoadingAttendances && (
                <p role="status">Carregando presenças...</p>
              )}

              {roomAttendances.length === 0 ? (
                !attendanceLoadFailed &&
                !isLoadingAttendances && (
                  <p>Nenhuma criança registrada até o momento.</p>
                )
              ) : (
                <div className="checkin-attendance-list">
                  {roomAttendances.map((item) => (
                    <div key={item.attendance_id}>
                      <div className="child-photo-identity">
                        <ChildAvatar
                          childId={item.child_id}
                          name={item.child_name}
                          accessToken={accessToken}
                        />
                        <strong>{item.child_name}</strong>
                      </div>
                      <span>
                        Entrada: {formatEventTime(item.checked_in_at)}
                      </span>
                      <span>Pager: {item.pager_code ?? 'Sem pager'}</span>
                      <button
                        type="button"
                        className="secondary-button reception-checkout-button"
                        onClick={() => void startCheckOut(item)}
                        disabled={
                          operationBusy ||
                          selectedChild !== null ||
                          checkoutAttendance !== null
                        }
                      >
                        Registrar saída
                      </button>
                    </div>
                  ))}
                </div>
              )}
              <div className="service-form-actions">
                <button
                  type="button"
                  className="secondary-button"
                  disabled={operationBusy || checkoutAttendance !== null}
                  onClick={() => void loadAttendances().catch(() => undefined)}
                >
                  Atualizar presenças
                </button>
                <button
                  type="button"
                  className="secondary-button reception-close-button"
                  disabled={
                    operationBusy ||
                    attendanceLoadFailed ||
                    selectedChild !== null ||
                    checkoutAttendance !== null ||
                    roomAttendances.length > 0
                  }
                  onClick={() =>
                    void closeSession(session.session_id, session.name)
                  }
                >
                  {isClosing ? 'Encerrando...' : 'Encerrar sessão'}
                </button>
              </div>
              {roomAttendances.length > 0 && (
                <p>Registre todas as saídas antes de encerrar esta sessão.</p>
              )}
            </div>
          </div>
        )}
      </section>
    </main>
  )
}
