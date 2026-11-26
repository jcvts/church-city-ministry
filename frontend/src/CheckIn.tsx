import {
    useCallback,
    useEffect,
    useMemo,
    useState,
    type FormEvent,
  } from 'react'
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
}

type CheckInProps = {
  accessToken: string
  service: Service
  session: Session
  onBack: () => void
}

type RegistrationForm = {
  child_name: string
  birth_date: string
  guardian_name: string
  guardian_phone: string
  relationship: string
}

const emptyRegistration: RegistrationForm = {
  child_name: '',
  birth_date: '',
  guardian_name: '',
  guardian_phone: '',
  relationship: '',
}

export default function CheckIn({
  accessToken,
  service,
  session,
  onBack,
}: CheckInProps) {
  const [search, setSearch] = useState('')
  const [children, setChildren] = useState<Child[]>([])
  const [attendances, setAttendances] = useState<Attendance[]>([])
  const [showRegistration, setShowRegistration] = useState(false)
  const [registration, setRegistration] =
    useState<RegistrationForm>(emptyRegistration)
    const [, setSelectedChild] = useState<Child | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [isRegistering, setIsRegistering] = useState(false)
  const [isOpening, setIsOpening] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [sessionStatus, setSessionStatus] = useState(session.status)

  const headers = useMemo(
    () => ({
      Authorization: `Bearer ${accessToken}`,
    }),
    [accessToken],
  )

  const loadAttendances = useCallback(async () => {
    const response = await fetch(
      `/api/services/${service.service_id}/attendances`,
      { headers },
    )

    if (!response.ok) {
      throw new Error('Não foi possível carregar as presenças.')
    }

    const data: Attendance[] = await response.json()

    setAttendances(
      data.filter(
        (item) =>
          item.room_id === session.room_id &&
          item.checked_out_at === null,
      ),
    )
  }, [headers, service.service_id, session.room_id])

  useEffect(() => {
    let cancelled = false

    async function loadInitialAttendances() {
      try {
        const response = await fetch(
          `/api/services/${service.service_id}/attendances`,
          { headers },
        )

        if (!response.ok) {
          throw new Error('Não foi possível carregar as presenças.')
        }

        const data: Attendance[] = await response.json()

        if (!cancelled) {
          setAttendances(
            data.filter(
              (item) =>
                item.room_id === session.room_id &&
                item.checked_out_at === null,
            ),
          )
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : 'Erro ao carregar as presenças.',
          )
        }
      }
    }

    void loadInitialAttendances()

    return () => {
      cancelled = true
    }
  }, [headers, service.service_id, session.room_id])

  async function searchChildren(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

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
      setError(
        err instanceof Error ? err.message : 'Erro na pesquisa.',
      )
    } finally {
      setIsLoading(false)
    }
  }

  async function performCheckIn(child: Child) {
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
        }),
      })

      if (!response.ok) {
        const data = await response.json()
        const messages: Record<string, string> = {
          'Child already checked in': 'Esta criança já está presente.',
          'Session is not open': 'A sessão não está aberta.',
          'Child is inactive': 'Esta criança está inativa.',
          'Family is inactive': 'A família está inativa.',
          'Child age is out of range':
            'A idade da criança não corresponde a esta sala.',
        }

        throw new Error(
          messages[data.detail] ??
            'Não foi possível realizar o check-in.',
        )
      }

      await loadAttendances()

      setSelectedChild(null)
      setSearch('')
      setChildren([])
      setNotice(`${child.full_name} entrou na sala com sucesso!`)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Erro no check-in.',
      )
    } finally {
      setIsLoading(false)
    }
  }

  async function registerChild(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setIsRegistering(true)
    setError(null)
    setNotice(null)

    try {
      const response = await fetch('/api/children', {
        method: 'POST',
        headers: {
          ...headers,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          ...registration,
          guardian_phone: registration.guardian_phone.trim() || null,
          relationship: registration.relationship || null,
        }),
      })

      if (!response.ok) {
        const body = await response.json().catch(() => null)

        const message =
          typeof body?.detail === 'string'
            ? body.detail
            : 'Não foi possível cadastrar a criança.'

        throw new Error(message)
      }

      const result: { child_id: string } = await response.json()

      const child: Child = {
        id: result.child_id,
        family_id: '',
        full_name: registration.child_name.trim(),
        birth_date: registration.birth_date,
      }

      setShowRegistration(false)
      setRegistration(emptyRegistration)
      setSearch(child.full_name)
      setChildren([child])
      setSelectedChild(child)
      setNotice('Cadastro realizado! Agora vamos registrar a entrada.')

      await performCheckIn(child)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Erro no cadastro.',
      )
    } finally {
      setIsRegistering(false)
    }
  }

  async function openSession() {
    setIsOpening(true)
    setError(null)

    try {
      const response = await fetch(
        `/api/sessions/${session.session_id}/open`,
        {
          method: 'POST',
          headers,
        },
      )

      if (!response.ok) {
        throw new Error('Não foi possível abrir a sessão.')
      }

      setSessionStatus('open')
      setNotice('Recepção aberta! Os check-ins estão liberados.')
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Erro ao abrir a sessão.',
      )
    } finally {
      setIsOpening(false)
    }
  }

  function updateRegistration(
    field: keyof RegistrationForm,
    value: string,
  ) {
    setRegistration((current) => ({
      ...current,
      [field]: value,
    }))
  }

  const alreadyPresent = new Set(
    attendances.map((item) => item.child_id),
  )

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <button type="button" onClick={onBack}>
          Voltar às sessões
        </button>
      </header>

      <section className="services-content checkin-content">
        <div className="sessions-heading">
          <p className="sessions-eyebrow">RECEPÇÃO KIDS</p>
          <h1>{session.name}</h1>
          <p>
            {service.name} · {session.min_age_years}–
            {session.max_age_years} anos
          </p>
          <p className={`session-status status-${sessionStatus}`}>
            {sessionStatus === 'open'
              ? 'Recepção aberta'
              : sessionStatus === 'closed'
                ? 'Sessão encerrada'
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
              disabled={isOpening}
            >
              {isOpening ? 'Abrindo...' : 'Abrir recepção'}
            </button>
          </div>
        )}

        {sessionStatus === 'closed' && (
          <div className="checkin-panel">
            <h2>Sessão encerrada</h2>
            <p>Não é possível registrar novas entradas.</p>
          </div>
        )}

        {error && <p role="alert" className="login-error">{error}</p>}
        {notice && <p role="status" className="checkin-notice">{notice}</p>}

        {sessionStatus === 'open' && (
          <>
            <div className="checkin-panel">
              <h2>Registrar entrada</h2>
              <p>Pesquise pelo nome da criança para iniciar o check-in.</p>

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
                  disabled={isLoading}
                >
                  Pesquisar
                </button>
              </form>

              {children.length > 0 && (
                <div className="checkin-child-list">
                  {children.map((child) => (
                    <div className="checkin-child" key={child.id}>
                      <div>
                        <strong>{child.full_name}</strong>
                        <span>
                          Nascimento: {new Date(
                            `${child.birth_date}T12:00:00`,
                          ).toLocaleDateString('pt-BR')}
                        </span>
                        {alreadyPresent.has(child.id) && (
                          <span className="checkin-present">
                            Já está presente
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        className="login-button"
                        disabled={
                          isLoading || alreadyPresent.has(child.id)
                        }
                        onClick={() => {
                          setSelectedChild(child)
                          void performCheckIn(child)
                        }}
                      >
                        Check-in
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="checkin-register-link">
                <p>Criança nova na igreja?</p>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setShowRegistration(!showRegistration)
                    setError(null)
                  }}
                >
                  {showRegistration
                    ? 'Cancelar cadastro'
                    : '+ Cadastrar nova criança'}
                </button>
              </div>

              {showRegistration && (
                <form className="service-form" onSubmit={registerChild}>
                  <h3>Cadastro de nova criança</h3>
                  <p>Informe os dados da criança e de seu responsável.</p>

                  <div className="form-field">
                    <label htmlFor="child-name">Nome completo</label>
                    <input
                      id="child-name"
                      required
                      value={registration.child_name}
                      onChange={(e) =>
                        updateRegistration('child_name', e.target.value)
                      }
                    />
                  </div>

                  <div className="form-field">
                    <label htmlFor="birth-date">Data de nascimento</label>
                    <input
                      id="birth-date"
                      type="date"
                      required
                      value={registration.birth_date}
                      onChange={(e) =>
                        updateRegistration('birth_date', e.target.value)
                      }
                    />
                  </div>

                  <div className="form-field">
                    <label htmlFor="guardian-name">Nome do responsável</label>
                    <input
                      id="guardian-name"
                      required
                      value={registration.guardian_name}
                      onChange={(e) =>
                        updateRegistration('guardian_name', e.target.value)
                      }
                    />
                  </div>
                  <div className="form-field">
                    <label htmlFor="guardian-phone">Telefone do responsável</label>
                    <input
                        id="guardian-phone"
                        type="tel"
                        inputMode="tel"
                        autoComplete="tel"
                        placeholder="+55 82 99999-9999"
                        value={registration.guardian_phone}
                        onChange={(e) =>
                        updateRegistration('guardian_phone', e.target.value)
                        }
                    />
                    <small className="form-hint">
                        Informe o código do país e o número, se possível.
                        Ex.: +55 82 99999-9999
                    </small>
                    </div>

                  <div className="form-field">
                    <label htmlFor="relationship">Parentesco</label>
                    <input
                      id="relationship"
                      placeholder="Ex.: mãe, pai, avó..."
                      value={registration.relationship}
                      onChange={(e) =>
                        updateRegistration('relationship', e.target.value)
                      }
                    />
                  </div>
                  <button
                    type="submit"
                    className="login-button"
                    disabled={isRegistering || isLoading}
                  >
                    {isRegistering ? 'Cadastrando...' : 'Cadastrar e fazer check-in'}
                  </button>
                </form>
              )}
            </div>

            <div className="checkin-panel">
              <h2>Crianças presentes</h2>
              <p>{attendances.length} criança(s) nesta sala.</p>

              {attendances.length === 0 ? (
                <p>Nenhuma criança registrada até o momento.</p>
              ) : (
                <div className="checkin-attendance-list">
                  {attendances.map((item) => (
                    <div key={item.attendance_id}>
                      <strong>{item.child_name}</strong>
                      <span>
                        Entrada às{' '}
                        {new Date(item.checked_in_at).toLocaleTimeString(
                          'pt-BR',
                          { hour: '2-digit', minute: '2-digit' },
                        )}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </section>
    </main>
  )
}
