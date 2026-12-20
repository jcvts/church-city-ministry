import { useEffect, useState } from 'react'
import type { Service } from './ServiceSelection'

type Session = {
  session_id: string
  service_id: string
  room_id: string
  name: string
  min_age_years: number
  max_age_years: number
  status: string
}

type Room = {
  id: string
  name: string
  min_age_years: number | null
  max_age_years: number | null
}

type SessionSelectionProps = {
  accessToken: string
  service: Service
  onBack: () => void
  onSelectSession: (session: Session) => void
  onOpenSchedule: () => void
}

function formatTime(value: string): string {
  return value.split('T')[1]?.slice(0, 5) ?? '--:--'
}

function formatStatus(status: string): string {
  const labels: Record<string, string> = {
    scheduled: 'Agendada',
    open: 'Aberta',
    closed: 'Encerrada',
    cancelled: 'Cancelada',
  }

  return labels[status] ?? status
}

export default function SessionSelection({
  accessToken,
  service,
  onBack,
  onSelectSession,
  onOpenSchedule,
}: SessionSelectionProps) {
  const [sessions, setSessions] = useState<Session[]>([])
  const [rooms, setRooms] = useState<Room[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()

    async function loadSessions() {
      setIsLoading(true)
      setError(null)

      try {
        const headers = {
          Authorization: `Bearer ${accessToken}`,
        }

        const [sessionsResponse, roomsResponse] = await Promise.all([
          fetch(
            `/api/sessions?service_id=${encodeURIComponent(service.service_id)}`,
            { headers, signal: controller.signal },
          ),
          fetch('/api/rooms', {
            headers,
            signal: controller.signal,
          }),
        ])

        if (!sessionsResponse.ok || !roomsResponse.ok) {
          throw new Error('Failed to load sessions or rooms')
        }

        const [sessionsData, roomsData]: [Session[], Room[]] =
          await Promise.all([sessionsResponse.json(), roomsResponse.json()])

        setSessions(sessionsData)
        setRooms(roomsData)
      } catch (error) {
        if (controller.signal.aborted) return

        console.error(error)
        setError('Não foi possível carregar as sessões e salas.')
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false)
        }
      }
    }

    void loadSessions()

    return () => controller.abort()
  }, [accessToken, service.service_id])

  function getRoomName(session: Session): string {
    return (
      rooms.find((room) => room.id === session.room_id)?.name ?? session.name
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

        <button type="button" onClick={onBack}>
          Voltar aos cultos
        </button>
      </header>

      <section className="services-content">
        <div className="sessions-heading">
          <div>
            <p className="sessions-eyebrow">CULTO SELECIONADO</p>
            <h1>{service.name}</h1>
            <p>
              {formatTime(service.starts_at)}
              {service.ends_at ? ` – ${formatTime(service.ends_at)}` : ''}
            </p>
          </div>
        </div>

        <div className="sessions-section-heading">
          <div>
            <h2>Salas e sessões</h2>
            <p>Selecione uma sala para continuar.</p>
          </div>
          <button
            type="button"
            className="secondary-button"
            onClick={onOpenSchedule}
          >
            Escala e atuação dos voluntários
          </button>
        </div>

        {isLoading && <p role="status">Carregando sessões...</p>}

        {error && (
          <p role="alert" className="login-error">
            {error}
          </p>
        )}

        {!isLoading && !error && sessions.length === 0 && (
          <p className="service-empty">
            Nenhuma sessão encontrada para este culto.
          </p>
        )}

        {!isLoading && !error && sessions.length > 0 && (
          <div className="sessions-list">
            {sessions.map((session) => (
              <button
                key={session.session_id}
                type="button"
                className="session-card"
                onClick={() => onSelectSession(session)}
              >
                <div className="session-card-top">
                  <strong>{getRoomName(session)}</strong>

                  <span className={`session-status status-${session.status}`}>
                    {formatStatus(session.status)}
                  </span>
                </div>

                <span className="session-age-range">
                  {session.min_age_years}–{session.max_age_years} anos
                </span>

                <span className="session-card-action">Entrar na sessão →</span>
              </button>
            ))}
          </div>
        )}
      </section>
    </main>
  )
}

export type { Session }
