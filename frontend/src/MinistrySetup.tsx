import { useEffect, useState, type FormEvent } from 'react'
import {
  defaultMinistryProfile,
  ministryRequest,
  type MinistryProfile,
  type MinistrySetupStatus,
  type SetupSection,
} from './ministryProfile'
import './MinistrySetup.css'

type Props = {
  accessToken: string
  onBack: () => void
  onOpenSection: (section: SetupSection) => void
  onProfileChanged: (profile: MinistryProfile) => void
  onComplete: () => void
}

export default function MinistrySetup({
  accessToken,
  onBack,
  onOpenSection,
  onProfileChanged,
  onComplete,
}: Props) {
  const [status, setStatus] = useState<MinistrySetupStatus | null>(null)
  const [draft, setDraft] = useState(defaultMinistryProfile)
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    ministryRequest<MinistrySetupStatus>(
      '/api/admin/initial-setup',
      accessToken,
      { signal: controller.signal },
    )
      .then((data) => {
        if (controller.signal.aborted) return
        setStatus(data)
        setDraft({
          church_name: data.church_name,
          ministry_name: data.ministry_name,
        })
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Falha na consulta.')
        }
      })
    return () => controller.abort()
  }, [accessToken, reload])

  const dirty =
    status !== null &&
    (draft.church_name !== status.church_name ||
      draft.ministry_name !== status.ministry_name)

  function leave() {
    if (
      !busy &&
      (!dirty || window.confirm('Sair sem salvar a alteração dos nomes?'))
    ) {
      onBack()
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !status || !dirty) return
    const names = {
      church_name: draft.church_name.trim(),
      ministry_name: draft.ministry_name.trim(),
    }
    if (!names.church_name || !names.ministry_name) {
      setError('Informe o nome da igreja e do ministério.')
      return
    }
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const data = await ministryRequest<MinistryProfile>(
        '/api/admin/ministry-profile',
        accessToken,
        { method: 'PATCH', body: JSON.stringify(names) },
      )
      setDraft(data)
      setStatus({ ...status, ...data })
      onProfileChanged(data)
      setMessage('Identificação salva.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Não foi possível salvar.')
    } finally {
      setBusy(false)
    }
  }

  async function finish() {
    if (busy || dirty || !status || status.setup_completed) return
    const warnings = [
      ...(status.active_rooms === 0 ? ['Nenhuma sala ativa cadastrada.'] : []),
      ...(status.pager_required && status.active_pagers === 0
        ? ['O uso de pager é obrigatório, mas não há pagers ativos.']
        : []),
    ]
    const prompt = [
      ...warnings,
      'Concluir a configuração inicial? Você poderá alterar as configurações depois pela administração.',
    ].join('\n\n')
    if (!window.confirm(prompt)) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await ministryRequest<{ setup_completed: boolean }>(
        '/api/admin/initial-setup/complete',
        accessToken,
        { method: 'POST', body: JSON.stringify({ confirmed: true }) },
      )
      onComplete()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Não foi possível concluir.')
    } finally {
      setBusy(false)
    }
  }

  const sections: {
    section: SetupSection
    title: string
    description: string
  }[] = status
    ? [
        {
          section: 'rooms',
          title: 'Salas e faixas etárias',
          description: `${status.active_rooms} sala(s) ativa(s). Configure as idades atendidas.`,
        },
        {
          section: 'recurring',
          title: 'Cultos recorrentes',
          description: `${status.active_recurring_services} programação(ões) ativa(s). Cultos avulsos podem ser criados na tela de cultos.`,
        },
        {
          section: 'pagers',
          title: 'Pagers',
          description: `${status.active_pagers} pager(s) ativo(s). Uso ${status.pager_required ? 'obrigatório' : 'opcional'}.`,
        },
        {
          section: 'volunteers',
          title: 'Voluntários',
          description: `${status.active_volunteers} voluntário(s) ativo(s).`,
        },
        {
          section: 'users',
          title: 'Usuários e permissões',
          description: `${status.active_volunteer_accounts} conta(s) ativa(s) de voluntário. Crie os acessos individuais da equipe.`,
        },
        {
          section: 'schedule',
          title: 'Escalas de voluntários',
          description: `${status.planned_assignments} atribuição(ões) registrada(s). Planeje a recepção e os monitores quando houver cultos.`,
        },
      ]
    : []

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <button type="button" onClick={leave} disabled={busy}>
          Voltar à administração
        </button>
      </header>
      <section className="services-content admin-content ministry-setup">
        <h1>
          {status?.setup_completed
            ? 'Configuração do ministério'
            : 'Configuração inicial do ministério'}
        </h1>
        {error && <p className="admin-error" role="alert">{error}</p>}
        {!status && !error && <p role="status">Carregando configuração...</p>}
        {!status && error && (
          <button
            type="button"
            className="secondary-button"
            onClick={() => {
              setError('')
              setReload((previous) => previous + 1)
            }}
          >
            Tentar novamente
          </button>
        )}
        {status && (
          <>
            <p className="admin-muted">
              {status.setup_completed
                ? 'Revise os dados e a preparação da equipe sempre que necessário.'
                : 'Prepare o sistema para o primeiro culto. Cada cadastro salvo fica disponível ao retomar esta configuração. Não é necessário preencher todas as etapas de uma vez.'}
            </p>
            <section className="admin-panel">
              <h2>Identificação</h2>
              <form className="admin-settings-form" onSubmit={save}>
                <div className="form-field">
                  <label htmlFor="setup-church">Nome da igreja</label>
                  <input
                    id="setup-church"
                    required
                    maxLength={120}
                    value={draft.church_name}
                    disabled={busy}
                    onChange={(event) => {
                      setDraft({ ...draft, church_name: event.target.value })
                      setMessage('')
                    }}
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="setup-ministry">Nome do ministério</label>
                  <input
                    id="setup-ministry"
                    required
                    maxLength={120}
                    value={draft.ministry_name}
                    disabled={busy}
                    onChange={(event) => {
                      setDraft({ ...draft, ministry_name: event.target.value })
                      setMessage('')
                    }}
                  />
                </div>
                <div className="admin-actions">
                  <button className="login-button" disabled={busy || !dirty}>
                    Salvar identificação
                  </button>
                </div>
                {message && <p role="status" className="admin-success">{message}</p>}
              </form>
            </section>
            <section aria-labelledby="setup-steps-title">
              <h2 id="setup-steps-title">Preparação para o culto</h2>
              {dirty && (
                <p className="admin-muted" role="status">
                  Salve a identificação antes de abrir outro cadastro.
                </p>
              )}
              <div className="services-list ministry-setup-grid">
                {sections.map((item) => (
                  <button
                    type="button"
                    className="service-card"
                    key={item.section}
                    disabled={busy || dirty}
                    onClick={() => onOpenSection(item.section)}
                  >
                    <strong>{item.title}</strong>
                    <span>{item.description}</span>
                  </button>
                ))}
              </div>
            </section>
            {!status.setup_completed && (
              <section className="admin-panel ministry-setup-finish">
                <h2>Concluir configuração inicial</h2>
                <p className="admin-muted">
                  Você pode concluir agora ou voltar à administração e continuar depois.
                  A conclusão não altera os cadastros nem as regras de check-in.
                </p>
                {status.active_rooms === 0 && (
                  <p className="admin-error">Cadastre pelo menos uma sala para iniciar a recepção.</p>
                )}
                {status.pager_required && status.active_pagers === 0 && (
                  <p className="admin-error">
                    Cadastre pagers ou torne seu uso opcional na gestão de pagers.
                  </p>
                )}
                <button
                  type="button"
                  className="login-button"
                  disabled={busy || dirty}
                  onClick={() => void finish()}
                >
                  {busy ? 'Aguarde...' : 'Concluir configuração'}
                </button>
              </section>
            )}
          </>
        )}
      </section>
    </main>
  )
}
