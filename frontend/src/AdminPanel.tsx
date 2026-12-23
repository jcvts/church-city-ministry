import { useEffect, useState, type FormEvent } from 'react'
import RecurringServices from './RecurringServices'
import AttendanceHistory from './AttendanceHistory'
import VolunteerStatistics from './VolunteerStatistics'
import {
  RoomManagement,
  UserManagement,
  VolunteerManagement,
} from './AdminManagement'
import './AdminPanel.css'
import MinistrySetup from './MinistrySetup'
import VolunteerSchedulePage from './VolunteerSchedulePage'
import type { MinistryProfile, SetupSection } from './ministryProfile'

type AdminPanelProps = {
  accessToken: string
  onBack: () => void
  initialView: 'menu' | 'setup'
  onProfileChanged: (profile: MinistryProfile) => void
}

type Settings = { pager_required: boolean }

type Pager = {
  id: string
  code: string
  is_active: boolean
  has_active_assignment: boolean
}

type AdminView =
  | 'menu'
  | 'setup'
  | 'schedule'
  | 'users'
  | 'volunteers'
  | 'rooms'
  | 'pagers'
  | 'recurring'
  | 'history'
  | 'volunteer-statistics'

function responseError(response: Response, fallback: string): Error {
  if (response.status === 401) {
    return new Error('Sua sessão expirou. Entre novamente no sistema.')
  }
  if (response.status === 403) {
    return new Error('Você não tem permissão para esta operação.')
  }
  return new Error(fallback)
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && !(error instanceof TypeError)
    ? error.message
    : fallback
}

function PagerRequirement({ accessToken }: { accessToken: string }) {
  const [saved, setSaved] = useState<boolean | null>(null)
  const [required, setRequired] = useState(false)
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [reload, setReload] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await fetch('/api/admin/settings', {
          headers: { Authorization: `Bearer ${accessToken}` },
          signal: controller.signal,
        })
        if (!response.ok) {
          throw responseError(
            response,
            response.status === 404
              ? 'As configurações do ministério ainda não foram inicializadas.'
              : 'Não foi possível consultar as configurações.',
          )
        }
        const data: Settings = await response.json()
        if (controller.signal.aborted) return
        setRequired(data.pager_required)
        setSaved(data.pager_required)
      } catch (err) {
        if (!controller.signal.aborted) {
          setSaved(null)
          setError(
            errorMessage(err, 'Não foi possível consultar as configurações.'),
          )
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [accessToken, reload])

  function retry() {
    setIsLoading(true)
    setSaved(null)
    setError(null)
    setMessage(null)
    setReload((current) => current + 1)
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saved === null || isLoading || isSaving || saved === required) return
    setIsSaving(true)
    setError(null)
    setMessage(null)
    try {
      const response = await fetch('/api/admin/settings', {
        method: 'PATCH',
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ pager_required: required }),
      })
      if (!response.ok) {
        throw responseError(
          response,
          'Não foi possível salvar as configurações.',
        )
      }
      const data: Settings = await response.json()
      setSaved(data.pager_required)
      setRequired(data.pager_required)
      setMessage('Configuração salva.')
    } catch (err) {
      setError(
        errorMessage(
          err,
          'Não foi possível confirmar o salvamento. Tente novamente.',
        ),
      )
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <section className="admin-panel" aria-labelledby="pager-requirement-title">
      <h2 id="pager-requirement-title">Obrigatoriedade do pager</h2>
      {isLoading ? (
        <p role="status">Carregando configuração...</p>
      ) : saved === null ? (
        <button type="button" className="secondary-button" onClick={retry}>
          Tentar novamente
        </button>
      ) : (
        <form className="admin-settings-form" onSubmit={save}>
          <label className="admin-switch-field">
            <input
              type="checkbox"
              checked={required}
              disabled={isSaving}
              onChange={(event) => {
                setRequired(event.target.checked)
                setMessage(null)
              }}
            />
            <span>Exigir pager na entrada</span>
          </label>
          <p className="admin-muted">
            {required
              ? 'A família precisa ter um pager para que a entrada seja registrada.'
              : 'A entrada pode ser registrada sem pager.'}
          </p>
          <div className="admin-actions">
            <button
              type="submit"
              className="login-button"
              disabled={isSaving || saved === required}
            >
              {isSaving ? 'Salvando...' : 'Salvar configuração'}
            </button>
          </div>
        </form>
      )}
      {error && (
        <p className="admin-error" role="alert">
          {error}
        </p>
      )}
      {message && (
        <p className="admin-success" role="status">
          {message}
        </p>
      )}
    </section>
  )
}

function pagerStatus(pager: Pager): 'in-use' | 'available' | 'inactive' {
  if (pager.has_active_assignment) return 'in-use'
  return pager.is_active ? 'available' : 'inactive'
}

const statusLabels = {
  'in-use': 'Em utilização',
  available: 'Disponível',
  inactive: 'Inativo',
}

function PagerInventory({ accessToken }: { accessToken: string }) {
  const [pagers, setPagers] = useState<Pager[]>([])
  const [code, setCode] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [reload, setReload] = useState(0)
  const [listError, setListError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await fetch('/api/admin/pagers', {
          headers: { Authorization: `Bearer ${accessToken}` },
          signal: controller.signal,
        })
        if (!response.ok) {
          throw responseError(response, 'Não foi possível consultar os pagers.')
        }
        const data: Pager[] = await response.json()
        if (!controller.signal.aborted) setPagers(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setListError(
            errorMessage(err, 'Não foi possível consultar os pagers.'),
          )
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [accessToken, reload])

  function refresh() {
    setListError(null)
    setIsLoading(true)
    setReload((current) => current + 1)
  }

  const isBusy = isLoading || isSaving
  const canEdit = !isBusy && listError === null

  async function createPager(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canEdit || !code.trim()) return
    setIsSaving(true)
    setActionError(null)
    setMessage(null)
    try {
      const response = await fetch('/api/admin/pagers', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ code: code.trim() }),
      })
      if (!response.ok) {
        throw responseError(
          response,
          response.status === 409
            ? 'Já existe um pager com esse número.'
            : 'Não foi possível cadastrar o pager.',
        )
      }
      setCode('')
      setMessage('Pager cadastrado com sucesso.')
    } catch (err) {
      setActionError(
        errorMessage(
          err,
          'Não foi possível confirmar o cadastro. Confira a lista antes de tentar novamente.',
        ),
      )
    } finally {
      refresh()
      setIsSaving(false)
    }
  }

  async function changeStatus(pager: Pager) {
    if (!canEdit || (pager.is_active && pager.has_active_assignment)) return
    setIsSaving(true)
    setActionError(null)
    setMessage(null)
    try {
      const response = await fetch(`/api/admin/pagers/${pager.id}`, {
        method: 'PATCH',
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ is_active: !pager.is_active }),
      })
      if (!response.ok) {
        throw responseError(
          response,
          response.status === 409
            ? 'Este pager está em utilização e não pode ser desativado.'
            : response.status === 404
              ? 'Pager não encontrado.'
              : 'Não foi possível alterar a situação do pager.',
        )
      }
      setMessage(pager.is_active ? 'Pager desativado.' : 'Pager ativado.')
    } catch (err) {
      setActionError(
        errorMessage(
          err,
          'Não foi possível confirmar a alteração. Confira a lista.',
        ),
      )
    } finally {
      refresh()
      setIsSaving(false)
    }
  }

  const counts = {
    available: pagers.filter((pager) => pagerStatus(pager) === 'available')
      .length,
    'in-use': pagers.filter((pager) => pagerStatus(pager) === 'in-use').length,
    inactive: pagers.filter((pager) => pagerStatus(pager) === 'inactive')
      .length,
  }

  return (
    <section className="admin-panel" aria-labelledby="inventory-title">
      <div className="admin-section-heading">
        <h2 id="inventory-title">Inventário de pagers</h2>
        <button
          type="button"
          className="secondary-button"
          disabled={isBusy}
          onClick={refresh}
        >
          Atualizar
        </button>
      </div>
      <form className="admin-pager-form" onSubmit={createPager}>
        <div className="form-field">
          <label htmlFor="new-pager-code">Número do pager</label>
          <input
            id="new-pager-code"
            type="text"
            placeholder="Ex.: 1-01"
            value={code}
            onChange={(event) => setCode(event.target.value)}
            disabled={!canEdit}
            required
          />
        </div>
        <button
          type="submit"
          className="login-button"
          disabled={!canEdit || !code.trim()}
        >
          + Cadastrar pager
        </button>
      </form>
      {actionError && (
        <p className="admin-error" role="alert">
          {actionError}
        </p>
      )}
      {message && (
        <p className="admin-success" role="status">
          {message}
        </p>
      )}
      {isLoading ? (
        <p role="status">Atualizando inventário...</p>
      ) : listError ? (
        <p className="admin-error" role="alert">
          {listError} Clique em Atualizar para tentar novamente.
        </p>
      ) : (
        <>
          <div className="admin-pager-stats">
            {(['available', 'in-use', 'inactive'] as const).map((status) => (
              <div className={`admin-stat admin-${status}`} key={status}>
                <strong>{counts[status]}</strong>
                <span>{statusLabels[status]}</span>
              </div>
            ))}
          </div>
          {pagers.length === 0 ? (
            <p className="admin-muted">Nenhum pager cadastrado.</p>
          ) : (
            <div className="admin-pager-list">
              {pagers.map((pager) => {
                const status = pagerStatus(pager)
                return (
                  <article key={pager.id} className="admin-pager-row">
                    <strong>{pager.code}</strong>
                    <span className={`admin-status admin-${status}`}>
                      {statusLabels[status]}
                    </span>
                    {pager.is_active && pager.has_active_assignment ? (
                      <span className="admin-muted admin-pager-action">
                        Aguarde a devolução
                      </span>
                    ) : (
                      <button
                        type="button"
                        className="secondary-button admin-pager-action"
                        disabled={!canEdit}
                        onClick={() => void changeStatus(pager)}
                        aria-label={`${pager.is_active ? 'Desativar' : 'Ativar'} pager ${pager.code}`}
                      >
                        {pager.is_active ? 'Desativar' : 'Ativar'}
                      </button>
                    )}
                  </article>
                )
              })}
            </div>
          )}
        </>
      )}
    </section>
  )
}

export default function AdminPanel({
  accessToken,
  onBack,
  initialView,
  onProfileChanged,
}: AdminPanelProps) {
  const [view, setView] = useState<AdminView>(initialView)
  const [returnView, setReturnView] = useState<'menu' | 'setup'>('menu')

  function backToMenu() {
    setView(returnView)
    setReturnView('menu')
  }

  function openSetupSection(section: SetupSection) {
    setReturnView('setup')
    setView(section)
  }

  if (view === 'setup') {
    return (
      <MinistrySetup
        accessToken={accessToken}
        onBack={() => setView('menu')}
        onOpenSection={openSetupSection}
        onProfileChanged={onProfileChanged}
        onComplete={onBack}
      />
    )
  }

  if (view === 'schedule') {
    return (
      <VolunteerSchedulePage
        accessToken={accessToken}
        onBack={backToMenu}
      />
    )
  }

  if (view === 'volunteer-statistics') {
    return (
      <VolunteerStatistics
        accessToken={accessToken}
        onBack={() => setView('menu')}
      />
    )
  }

  if (view === 'history') {
    return (
      <AttendanceHistory
        mode="consolidated"
        accessToken={accessToken}
        onBack={() => setView('menu')}
      />
    )
  }

  if (view === 'recurring') {
    return (
      <RecurringServices
        accessToken={accessToken}
        onBack={backToMenu}
      />
    )
  }

  const titles = {
    menu: 'Administração',
    users: 'Usuários e permissões',
    volunteers: 'Voluntários',
    rooms: 'Salas e faixas etárias',
    pagers: 'Gestão de pagers',
  }

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <button
          type="button"
          onClick={view === 'menu' ? onBack : backToMenu}
        >
          {view === 'menu'
            ? 'Voltar aos cultos'
            : returnView === 'setup'
              ? 'Voltar à configuração do ministério'
              : 'Voltar à administração'}
        </button>
      </header>
      <section className="services-content admin-content">
        <h1>{titles[view]}</h1>
        {view === 'menu' && (
          <div className="services-list admin-menu">
            <button
              className="service-card"
              type="button"
              onClick={() => setView('setup')}
            >
              <strong>Configuração do ministério</strong>
              <span>Identificação e preparação para o culto.</span>
            </button>
            <button
              className="service-card"
              type="button"
              onClick={() => setView('users')}
            >
              <strong>Usuários e permissões</strong>
              <span>Gerenciar contas de acesso.</span>
            </button>
            <button
              className="service-card"
              type="button"
              onClick={() => setView('volunteers')}
            >
              <strong>Voluntários</strong>
              <span>Gerenciar a equipe do ministério.</span>
            </button>
            <button
              className="service-card"
              type="button"
              onClick={() => setView('volunteer-statistics')}
            >
              <strong>Atuação dos voluntários</strong>
              <span>Consultar estatísticas e atuações confirmadas.</span>
            </button>
            <button
              className="service-card"
              type="button"
              onClick={() => setView('rooms')}
            >
              <strong>Salas e faixas etárias</strong>
              <span>Cadastrar salas e definir as idades atendidas.</span>
            </button>
            <button
              className="service-card"
              type="button"
              onClick={() => setView('pagers')}
            >
              <strong>Pagers</strong>
              <span>Cadastrar e controlar a disponibilidade.</span>
            </button>
            <button
              className="service-card"
              type="button"
              onClick={() => setView('recurring')}
            >
              <strong>Cultos recorrentes</strong>
              <span>Gerenciar a programação dos cultos.</span>
            </button>
            <button
              className="service-card"
              type="button"
              onClick={() => setView('history')}
            >
              <strong>Histórico de presenças</strong>
              <span>
                Consultar registros de entrada, saída e regularização.
              </span>
            </button>
          </div>
        )}
        {view === 'users' && <UserManagement accessToken={accessToken} />}
        {view === 'volunteers' && (
          <VolunteerManagement accessToken={accessToken} />
        )}
        {view === 'rooms' && <RoomManagement accessToken={accessToken} />}
        {view === 'pagers' && (
          <>
            <PagerRequirement accessToken={accessToken} />
            <PagerInventory accessToken={accessToken} />
          </>
        )}
      </section>
    </main>
  )
}
