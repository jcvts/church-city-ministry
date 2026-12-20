import { useEffect, useState, type FormEvent } from 'react'
import './SessionClosureHistory.css'

type Event = {
  id: string
  action: 'closed' | 'reopened'
  occurred_at: string
  user_id: string
  username: string
  reason: string | null
}

type History = {
  session_id: string
  status: string
  can_reopen: boolean
  events: Event[]
}

type Props = {
  accessToken: string
  sessionId: string
  sessionStatus: string
  busy: boolean
  onReopen: (reason: string) => Promise<boolean>
}

function formatTime(value: string): string {
  return new Date(value).toLocaleString('pt-BR', {
    dateStyle: 'short',
    timeStyle: 'short',
  })
}

export default function SessionClosureHistory({
  accessToken,
  sessionId,
  sessionStatus,
  busy,
  onReopen,
}: Props) {
  const [history, setHistory] = useState<History | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [reload, setReload] = useState(0)
  const [reason, setReason] = useState('')
  const [showForm, setShowForm] = useState(false)
  const closed = sessionStatus === 'closed'

  useEffect(() => {
    const controller = new AbortController()

    async function load() {
      try {
        const response = await fetch(
          `/api/sessions/${sessionId}/closure-history`,
          {
            headers: { Authorization: `Bearer ${accessToken}` },
            signal: controller.signal,
          },
        )
        if (!response.ok) {
          throw new Error(
            response.status === 401
              ? 'Sua sessão de acesso expirou. Entre novamente.'
              : 'Não foi possível consultar o histórico da sala.',
          )
        }
        const data: History = await response.json()
        if (!controller.signal.aborted) setHistory(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setHistory(null)
          setError(
            err instanceof Error && !(err instanceof TypeError)
              ? err.message
              : 'Não foi possível consultar o histórico da sala.',
          )
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }

    void load()
    return () => controller.abort()
  }, [accessToken, sessionId, reload])

  function refresh() {
    setLoading(true)
    setError(null)
    setReload((current) => current + 1)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || loading || !closed || !history?.can_reopen || !reason.trim())
      return
    await onReopen(reason.trim())
  }

  const canReopen = closed && !loading && !error && history?.can_reopen
  const changed = history !== null && history.status !== sessionStatus

  return (
    <section className={closed ? 'checkin-panel' : 'closure-history-panel'}>
      {closed && (
        <>
          <h2>Sessão encerrada</h2>
          <p>
            Não é possível registrar novas entradas enquanto a sessão estiver
            encerrada.
          </p>
          {loading && (
            <p role="status">Verificando possibilidade de reabertura...</p>
          )}
          {canReopen && !showForm && (
            <button
              type="button"
              className="login-button closure-reopen-button"
              disabled={busy}
              onClick={() => setShowForm(true)}
            >
              Reabrir sessão
            </button>
          )}
          {canReopen && showForm && (
            <form className="closure-reopen-form" onSubmit={submit}>
              <p>
                Confirme que a sala está pronta para receber crianças novamente.
              </p>
              <div className="form-field">
                <label htmlFor="reopen-reason">Motivo da reabertura</label>
                <textarea
                  id="reopen-reason"
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  rows={3}
                  maxLength={500}
                  required
                  disabled={busy}
                  placeholder="Ex.: Sessão encerrada por engano."
                />
              </div>
              <div className="service-form-actions">
                <button
                  type="button"
                  className="secondary-button"
                  disabled={busy}
                  onClick={() => {
                    setShowForm(false)
                    setReason('')
                  }}
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="login-button"
                  disabled={busy || !reason.trim()}
                >
                  {busy ? 'Aguarde...' : 'Confirmar reabertura'}
                </button>
              </div>
            </form>
          )}
          {!loading && !error && !canReopen && !changed && (
            <p className="closure-history-muted">
              Somente sessões encerradas de cultos do dia, não cancelados, podem
              ser reabertas.
            </p>
          )}
        </>
      )}
      {changed && (
        <p className="checkin-feedback-error" role="status">
          O estado da sessão foi alterado em outro acesso. Volte à lista de
          salas e entre novamente para atualizar.
        </p>
      )}
      <details className="closure-history-details">
        <summary>Histórico de encerramentos e reaberturas</summary>
        <div className="closure-history-actions">
          <button
            type="button"
            className="secondary-button"
            disabled={busy || loading}
            onClick={refresh}
          >
            Atualizar histórico
          </button>
        </div>
        {loading ? (
          <p role="status">Carregando histórico...</p>
        ) : error ? (
          <p role="alert">{error}</p>
        ) : history?.events.length ? (
          <ol className="closure-history-list">
            {history.events.map((item) => (
              <li key={item.id}>
                <div className="closure-event-heading">
                  <strong>
                    {item.action === 'closed'
                      ? 'Sessão encerrada'
                      : 'Sessão reaberta'}
                  </strong>
                  <time dateTime={item.occurred_at}>
                    {formatTime(item.occurred_at)}
                  </time>
                </div>
                <span>Registrado por: {item.username}</span>
                {item.reason && <p>Motivo: {item.reason}</p>}
              </li>
            ))}
          </ol>
        ) : (
          <p className="closure-history-muted">
            Nenhum evento de encerramento ou reabertura registrado. Sessões
            anteriores à implantação desta função não possuem esse histórico.
          </p>
        )}
      </details>
      {closed && error && (
        <p role="alert" className="checkin-feedback-error">
          {error} Use Atualizar histórico para tentar novamente.
        </p>
      )}
    </section>
  )
}
