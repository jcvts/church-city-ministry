import { useEffect, useRef, useState, type FormEvent } from 'react'
import AttendanceHistory from './AttendanceHistory'
import { displayAge, displayBirthDate, displayPhone } from './displayFormat'
import ChildAvatar from './ChildAvatar'
import ChildPhotoFields from './ChildPhotoFields'
import { photoPayload, type PhotoDraft } from './childPhoto'

export type ReceptionChild = {
  id: string
  family_id: string
  full_name: string
  birth_date: string
}

type FamilyChild = ReceptionChild & { is_active: boolean }

type FamilyGuardian = {
  id: string
  full_name: string
  phone: string | null
  relationship: string | null
  is_active: boolean
  authorized_pickup: boolean
  authorization_mixed: boolean
}

type FamilyProfile = {
  id: string
  is_active: boolean
  children: FamilyChild[]
  guardians: FamilyGuardian[]
}

type ChildDraft = {
  full_name: string
  birth_date: string
  photo?: PhotoDraft | null
}
type GuardianDraft = {
  full_name: string
  phone: string
  relationship: string
  authorized_pickup: boolean
}
type ChildRow = ChildDraft & { key: number }
type GuardianRow = GuardianDraft & { key: number }

type Editor =
  | { kind: 'add-child'; draft: ChildDraft }
  | { kind: 'edit-child'; id: string; draft: ChildDraft }
  | { kind: 'add-guardian'; draft: GuardianDraft }
  | { kind: 'edit-guardian'; id: string; draft: GuardianDraft }
  | {
      kind: 'permissions'
      guardian: FamilyGuardian
      choice: '' | 'allow' | 'deny'
      relationship: string
    }

type Props = {
  accessToken: string
  userRole: 'admin' | 'volunteer'
  onBack: () => void
  onSelectChild?: (child: ReceptionChild) => void
  initialView?: 'search' | 'create'
  initialQuery?: string
  initialFamilyId?: string
}

const emptyChild: ChildDraft = { full_name: '', birth_date: '' }
const emptyGuardian: GuardianDraft = {
  full_name: '',
  phone: '',
  relationship: '',
  authorized_pickup: true,
}

function localDate(): string {
  const now = new Date()
  return [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, '0'),
    String(now.getDate()).padStart(2, '0'),
  ].join('-')
}

function guardianDraft(guardian: FamilyGuardian): GuardianDraft {
  return {
    full_name: guardian.full_name,
    phone: guardian.phone ?? '',
    relationship: guardian.relationship ?? '',
    authorized_pickup: guardian.authorized_pickup,
  }
}

async function childPayload(draft: ChildDraft) {
  if (!draft.full_name.trim() || !draft.birth_date) {
    throw new Error('Informe o nome e a data de nascimento da criança.')
  }
  if (draft.birth_date > localDate()) {
    throw new Error('A data de nascimento não pode estar no futuro.')
  }
  return {
    full_name: draft.full_name.trim(),
    birth_date: draft.birth_date,
    ...(draft.photo !== undefined
      ? { photo: await photoPayload(draft.photo) }
      : {}),
  }
}

function guardianPayload(draft: GuardianDraft) {
  if (!draft.full_name.trim()) {
    throw new Error('Informe o nome do responsável.')
  }
  return {
    full_name: draft.full_name.trim(),
    phone: draft.phone.trim() || null,
    relationship: draft.relationship.trim() || null,
    authorized_pickup: draft.authorized_pickup,
  }
}

async function request<T>(
  token: string,
  url: string,
  method: 'GET' | 'POST' | 'PATCH' = 'GET',
  body?: object,
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch(url, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
    ...(signal ? { signal } : {}),
  })

  if (!response.ok) {
    const data: unknown = await response.json().catch(() => null)
    const detail =
      data && typeof data === 'object' && 'detail' in data ? data.detail : null
    const messages: Record<string, string> = {
      'Family not found': 'Família não encontrada.',
      'Family is inactive': 'A família está inativa.',
      'Child not found': 'Criança não encontrada.',
      'Guardian not found': 'Responsável não encontrado.',
      'Guardian not found in family':
        'Responsável não encontrado nesta família.',
      'Guardian is inactive': 'O responsável está inativo.',
      'Register a child before adding a guardian':
        'Cadastre uma criança antes de incluir o responsável.',
      'Birth date cannot be in the future':
        'A data de nascimento não pode estar no futuro.',
      'Child name cannot be blank': 'Informe o nome da criança.',
      'Guardian name cannot be blank': 'Informe o nome do responsável.',
      'Guardian authorization is required for the photo':
        'Confirme a autorização do responsável para a fotografia.',
      'Photo exceeds the 5 MB limit': 'A fotografia excede o limite de 5 MB.',
      'Photo is empty or exceeds the 5 MB limit':
        'Selecione uma fotografia válida de até 5 MB.',
      'Photo dimensions exceed the limit':
        'A resolução da fotografia é muito alta.',
      'Invalid photo encoding': 'Não foi possível ler a fotografia.',
      'Invalid photo; use JPEG, PNG or WebP':
        'Imagem inválida. Use JPEG, PNG ou WebP.',
      'Animated images are not accepted': 'Selecione uma fotografia estática.',
    }
    const statusMessages: Record<number, string> = {
      401: 'Sua sessão expirou. Entre novamente no sistema.',
      403: 'Você não tem permissão para realizar esta operação.',
      404: 'Cadastro não encontrado.',
      409: 'Não foi possível salvar devido a um conflito no cadastro.',
      422: 'Confira os dados preenchidos, incluindo datas e telefones.',
    }
    throw new Error(
      (typeof detail === 'string' ? messages[detail] : undefined) ??
        statusMessages[response.status] ??
        'Não foi possível concluir a operação. Tente novamente.',
    )
  }

  return response.json() as Promise<T>
}

function ChildFields({
  draft,
  onChange,
  accessToken,
  childId,
}: {
  draft: ChildDraft
  onChange: (draft: ChildDraft) => void
  accessToken: string
  childId?: string
}) {
  const [today] = useState(localDate)
  const age = displayAge(draft.birth_date, today)

  return (
    <div className="family-fields">
      <label className="form-field">
        Nome completo da criança
        <input
          required
          value={draft.full_name}
          onChange={(e) => onChange({ ...draft, full_name: e.target.value })}
        />
      </label>
      <label className="form-field">
        Data de nascimento
        <input
          type="date"
          required
          value={draft.birth_date}
          onChange={(e) => onChange({ ...draft, birth_date: e.target.value })}
        />
        {age && <small className="form-hint">Idade atual: {age}</small>}
      </label>
      <ChildPhotoFields
        draft={draft.photo}
        childId={childId}
        name={draft.full_name}
        accessToken={accessToken}
        onChange={(photo) => onChange({ ...draft, photo })}
      />
    </div>
  )
}

function GuardianFields({
  draft,
  onChange,
  includePermissions,
}: {
  draft: GuardianDraft
  onChange: (draft: GuardianDraft) => void
  includePermissions: boolean
}) {
  return (
    <div className="family-fields">
      <label className="form-field">
        Nome completo do responsável
        <input
          required
          value={draft.full_name}
          onChange={(e) => onChange({ ...draft, full_name: e.target.value })}
        />
      </label>
      <label className="form-field">
        Telefone (opcional)
        <input
          type="tel"
          inputMode="tel"
          autoComplete="tel"
          placeholder="(82) 99999-9999"
          value={draft.phone}
          onChange={(e) => onChange({ ...draft, phone: e.target.value })}
        />
      </label>
      {includePermissions && (
        <>
          <label className="form-field">
            Parentesco (opcional)
            <input
              value={draft.relationship}
              placeholder="Ex.: mãe, pai, avó"
              onChange={(e) =>
                onChange({ ...draft, relationship: e.target.value })
              }
            />
          </label>
          <label className="checkbox-field family-permission-check">
            <input
              type="checkbox"
              checked={draft.authorized_pickup}
              onChange={(e) =>
                onChange({ ...draft, authorized_pickup: e.target.checked })
              }
            />
            Autorizado a retirar as crianças da família
          </label>
        </>
      )}
    </div>
  )
}

function permissionLabel(guardian: FamilyGuardian): string {
  if (!guardian.is_active) return 'Inativo — não pode retirar'
  if (guardian.authorization_mixed)
    return 'Autorizações específicas por criança'
  return guardian.authorized_pickup
    ? 'Autorizado para todas as crianças'
    : 'Não autorizado para retirada'
}

function familyTitle(family: FamilyProfile): string {
  return (
    family.guardians.map((item) => item.full_name).join(' / ') ||
    family.children.map((item) => item.full_name).join(' / ') ||
    'Família sem membros cadastrados'
  )
}

export default function FamilyManagement({
  accessToken,
  userRole,
  onBack,
  onSelectChild,
  initialView = 'search',
  initialQuery = '',
  initialFamilyId,
}: Props) {
  const [view, setView] = useState<'search' | 'create' | 'detail'>(
    initialFamilyId ? 'detail' : initialView,
  )
  const [today] = useState(localDate)
  const [query, setQuery] = useState(initialQuery)
  const [results, setResults] = useState<FamilyProfile[] | null>(null)
  const [family, setFamily] = useState<FamilyProfile | null>(null)
  const [historyChild, setHistoryChild] = useState<FamilyChild | null>(null)
  const [familyId, setFamilyId] = useState(initialFamilyId ?? '')
  const [children, setChildren] = useState<ChildRow[]>([
    {
      ...emptyChild,
      full_name: initialView === 'create' ? initialQuery : '',
      key: 0,
    },
  ])
  const [guardians, setGuardians] = useState<GuardianRow[]>([
    { ...emptyGuardian, key: 1 },
  ])
  const nextKey = useRef(2)
  const [editor, setEditor] = useState<Editor | null>(null)
  const editorRef = useRef<HTMLElement>(null)
  const editorKind = editor?.kind
  const [busy, setBusy] = useState(Boolean(initialFamilyId))
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const isAdmin = userRole === 'admin'

  useEffect(() => {
    if (editorKind) editorRef.current?.scrollIntoView({ block: 'nearest' })
  }, [editorKind])

  useEffect(() => {
    if (!initialFamilyId) return
    const controller = new AbortController()

    async function loadInitial() {
      try {
        const data = await request<FamilyProfile>(
          accessToken,
          `/api/families/${initialFamilyId}?include_permissions=true`,
          'GET',
          undefined,
          controller.signal,
        )
        if (!controller.signal.aborted) setFamily(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            err instanceof Error ? err.message : 'Erro ao consultar família.',
          )
        }
      } finally {
        if (!controller.signal.aborted) setBusy(false)
      }
    }

    void loadInitial()
    return () => controller.abort()
  }, [accessToken, initialFamilyId])

  function fail(err: unknown) {
    setError(
      err instanceof Error ? err.message : 'Erro ao concluir a operação.',
    )
  }

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setResults(null)
    setError(null)
    setNotice(null)
    try {
      const data = await request<FamilyProfile[]>(
        accessToken,
        `/api/families/search?q=${encodeURIComponent(query.trim())}`,
      )
      setResults(data)
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  async function openFamily(id: string) {
    if (busy) return
    setView('detail')
    setFamilyId(id)
    setFamily(null)
    setEditor(null)
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const data = await request<FamilyProfile>(
        accessToken,
        `/api/families/${id}?include_permissions=true`,
      )
      setFamily(data)
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  function beginCreate() {
    setChildren([{ ...emptyChild, key: nextKey.current++ }])
    setGuardians([{ ...emptyGuardian, key: nextKey.current++ }])
    setError(null)
    setNotice(null)
    setView('create')
  }

  function backToSearch() {
    if (busy) return
    setView('search')
    setResults(null)
    setFamily(null)
    setEditor(null)
    setError(null)
    setNotice(null)
  }

  function openEditor(next: Editor) {
    setEditor(next)
    setError(null)
    setNotice(null)
  }

  async function submitFamily(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const data = await request<FamilyProfile>(
        accessToken,
        '/api/families',
        'POST',
        {
          children: await Promise.all(children.map(childPayload)),
          guardians: guardians.map(guardianPayload),
        },
      )
      setFamily(data)
      setFamilyId(data.id)
      setView('detail')
      setNotice('Família cadastrada com sucesso.')
      setResults(null)
      setChildren([{ ...emptyChild, key: 0 }])
      setGuardians([{ ...emptyGuardian, key: 1 }])
      if (
        onSelectChild &&
        data.children.length === 1 &&
        data.children[0]?.is_active
      ) {
        onSelectChild(data.children[0])
      }
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  // Call only after a successful write. If the refresh fails, do not repeat it.
  async function refreshAfterWrite(id: string, message: string) {
    setEditor(null)
    setNotice(message)
    setFamily(null)
    setResults(null)
    try {
      const data = await request<FamilyProfile>(
        accessToken,
        `/api/families/${id}?include_permissions=true`,
      )
      setFamily(data)
    } catch {
      setError(
        'O cadastro foi salvo, mas não foi possível atualizar os dados. Consulte a família novamente.',
      )
    }
  }

  async function submitEditor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!family || !editor || busy) return
    setBusy(true)
    setError(null)
    setNotice(null)
    const id = family.id
    try {
      switch (editor.kind) {
        case 'add-child': {
          const child = await request<ReceptionChild>(
            accessToken,
            `/api/families/${id}/children`,
            'POST',
            await childPayload(editor.draft),
          )
          setEditor(null)
          if (onSelectChild) {
            onSelectChild(child)
            return
          }
          break
        }
        case 'edit-child':
          await request(
            accessToken,
            `/api/children/${editor.id}`,
            'PATCH',
            await childPayload(editor.draft),
          )
          break
        case 'add-guardian':
          await request(
            accessToken,
            `/api/families/${id}/guardians`,
            'POST',
            guardianPayload(editor.draft),
          )
          break
        case 'edit-guardian': {
          const payload = guardianPayload(editor.draft)
          await request(accessToken, `/api/guardians/${editor.id}`, 'PATCH', {
            full_name: payload.full_name,
            phone: payload.phone,
          })
          break
        }
        case 'permissions': {
          if (!editor.choice)
            throw new Error('Selecione a autorização desejada.')
          const relationship = editor.relationship.trim()
          await request(
            accessToken,
            `/api/families/${id}/guardians/${editor.guardian.id}/permissions`,
            'PATCH',
            {
              authorized_pickup: editor.choice === 'allow',
              ...(relationship !== (editor.guardian.relationship ?? '').trim()
                ? { relationship: relationship || null }
                : {}),
            },
          )
          break
        }
      }
      await refreshAfterWrite(id, 'Cadastro atualizado com sucesso.')
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  async function changeStatus(
    kind: 'family' | 'child' | 'guardian',
    memberId: string,
    name: string,
    isActive: boolean,
  ) {
    if (!isAdmin || !family || busy || editor) return
    const action = isActive ? 'Desativar' : 'Reativar'
    const message = isActive
      ? `${action} ${name}? Isso não registra saídas nem libera pagers.`
      : `${action} ${name}?`
    if (!window.confirm(message)) return
    const url =
      kind === 'family'
        ? `/api/families/${memberId}`
        : `/api/admin/${kind === 'child' ? 'children' : 'guardians'}/${memberId}/status`
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await request(accessToken, url, 'PATCH', { is_active: !isActive })
      await refreshAfterWrite(family.id, 'Situação atualizada com sucesso.')
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  function statusButton(
    kind: 'family' | 'child' | 'guardian',
    id: string,
    name: string,
    active: boolean,
  ) {
    if (!isAdmin) return null
    return (
      <button
        type="button"
        className="secondary-button family-status-action"
        disabled={busy || editor !== null}
        onClick={() => void changeStatus(kind, id, name, active)}
      >
        {active ? 'Desativar' : 'Reativar'}
      </button>
    )
  }

  if (historyChild) {
    return (
      <AttendanceHistory
        mode="individual"
        accessToken={accessToken}
        child={historyChild}
        onBack={() => setHistoryChild(null)}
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
        <button type="button" onClick={onBack} disabled={busy}>
          {onSelectChild ? 'Voltar à recepção' : 'Voltar'}
        </button>
      </header>

      <section className="services-content family-content">
        <div className="family-heading">
          <div>
            <h1>{view === 'create' ? 'Cadastrar família' : 'Famílias'}</h1>
            {onSelectChild && (
              <p>
                Cadastre ou selecione a criança para continuar na sala atual.
              </p>
            )}
          </div>
          {view === 'search' ? (
            <button
              className="login-button family-primary"
              type="button"
              onClick={beginCreate}
              disabled={busy}
            >
              + Cadastrar nova família
            </button>
          ) : (
            <button
              className="secondary-button"
              type="button"
              onClick={backToSearch}
              disabled={busy}
            >
              Voltar à pesquisa
            </button>
          )}
        </div>

        {notice && (
          <p role="status" className="checkin-notice">
            {notice}
          </p>
        )}
        {error && !editor && view !== 'create' && (
          <p role="alert" className="family-error">
            {error}
          </p>
        )}

        {view === 'search' && (
          <section className="family-panel">
            <form className="family-search" onSubmit={search}>
              <label className="form-field">
                Nome da criança, responsável ou telefone
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Ex.: Maria, Ana ou 82999999999"
                  disabled={busy}
                />
              </label>
              <button
                type="submit"
                className="login-button family-primary"
                disabled={busy}
              >
                {busy ? 'Pesquisando...' : 'Pesquisar'}
              </button>
            </form>

            {results !== null && (
              <div className="family-list">
                {results.length === 0 && <p>Nenhuma família encontrada.</p>}
                {results.map((item) => (
                  <article className="family-row" key={item.id}>
                    <div className="family-row-info">
                      <strong>{familyTitle(item)}</strong>
                      <span
                        className={
                          item.is_active ? 'family-active' : 'family-inactive'
                        }
                      >
                        {item.is_active ? 'Família ativa' : 'Família inativa'}
                      </span>
                      <span>
                        Crianças:{' '}
                        {item.children
                          .map((child) => child.full_name)
                          .join(', ') || 'Nenhuma'}
                      </span>
                      <span>
                        {item.guardians
                          .map((guardian) => displayPhone(guardian.phone))
                          .filter(Boolean)
                          .join(' · ') || 'Sem telefone informado'}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={busy}
                      onClick={() => void openFamily(item.id)}
                    >
                      Abrir família
                    </button>
                  </article>
                ))}
              </div>
            )}
          </section>
        )}

        {view === 'create' && (
          <form className="family-panel family-form" onSubmit={submitFamily}>
            <fieldset disabled={busy}>
              <div className="family-section-title">
                <h2>Crianças</h2>
              </div>
              {children.map((child, index) => (
                <div className="family-field-card" key={child.key}>
                  <div className="family-section-title">
                    <h3>
                      {children.length > 1
                        ? `Criança ${index + 1}`
                        : 'Dados da criança'}
                    </h3>
                    {children.length > 1 && (
                      <button
                        className="family-text-button"
                        type="button"
                        onClick={() =>
                          setChildren((current) =>
                            current.filter((item) => item.key !== child.key),
                          )
                        }
                      >
                        Remover
                      </button>
                    )}
                  </div>
                  <ChildFields
                    accessToken={accessToken}
                    draft={child}
                    onChange={(draft) =>
                      setChildren((current) =>
                        current.map((item) =>
                          item.key === child.key
                            ? { ...draft, key: item.key }
                            : item,
                        ),
                      )
                    }
                  />
                </div>
              ))}
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  const key = nextKey.current++
                  setChildren((current) => [...current, { ...emptyChild, key }])
                }}
              >
                + Adicionar outra criança
              </button>

              <div className="family-section-title">
                <h2>Responsáveis</h2>
              </div>
              {guardians.map((guardian, index) => (
                <div className="family-field-card" key={guardian.key}>
                  <div className="family-section-title">
                    <h3>
                      {guardians.length > 1
                        ? `Responsável ${index + 1}`
                        : 'Dados do responsável'}
                    </h3>
                    {guardians.length > 1 && (
                      <button
                        className="family-text-button"
                        type="button"
                        onClick={() =>
                          setGuardians((current) =>
                            current.filter((item) => item.key !== guardian.key),
                          )
                        }
                      >
                        Remover
                      </button>
                    )}
                  </div>
                  <GuardianFields
                    draft={guardian}
                    includePermissions
                    onChange={(draft) =>
                      setGuardians((current) =>
                        current.map((item) =>
                          item.key === guardian.key
                            ? { ...draft, key: item.key }
                            : item,
                        ),
                      )
                    }
                  />
                </div>
              ))}
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  const key = nextKey.current++
                  setGuardians((current) => [
                    ...current,
                    { ...emptyGuardian, authorized_pickup: false, key },
                  ])
                }}
              >
                + Adicionar outro responsável
              </button>
              {error && (
                <p role="alert" className="family-error">
                  {error}
                </p>
              )}
              <div className="family-actions">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={backToSearch}
                >
                  Cancelar
                </button>
                <button type="submit" className="login-button family-primary">
                  {busy ? 'Salvando...' : 'Salvar família'}
                </button>
              </div>
            </fieldset>
          </form>
        )}

        {view === 'detail' && !family && (
          <section className="family-panel">
            {busy ? (
              <p role="status">Consultando família...</p>
            ) : (
              <button
                type="button"
                className="secondary-button"
                onClick={() => void openFamily(familyId)}
              >
                Consultar novamente
              </button>
            )}
          </section>
        )}

        {view === 'detail' && family && (
          <>
            <section className="family-panel">
              <div className="family-section-title">
                <div className="family-row-info">
                  <h2>{familyTitle(family)}</h2>
                  <span
                    className={
                      family.is_active ? 'family-active' : 'family-inactive'
                    }
                  >
                    {family.is_active ? 'Família ativa' : 'Família inativa'}
                  </span>
                </div>
                {statusButton(
                  'family',
                  family.id,
                  'esta família',
                  family.is_active,
                )}
              </div>

              <div className="family-section-title family-group-heading">
                <h3>Crianças</h3>
                {family.is_active && (
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={busy || editor !== null}
                    onClick={() =>
                      openEditor({
                        kind: 'add-child',
                        draft: { ...emptyChild },
                      })
                    }
                  >
                    + Adicionar criança
                  </button>
                )}
              </div>
              <div className="family-list">
                {family.children.map((child) => (
                  <article className="family-row" key={child.id}>
                    <div className="family-row-info">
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
                          today,
                          'Idade atual',
                        )}
                      </span>
                      {!child.is_active && (
                        <span className="family-inactive">Criança inativa</span>
                      )}
                    </div>
                    <div className="family-actions">
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={busy || editor !== null}
                        onClick={() =>
                          openEditor({
                            kind: 'edit-child',
                            id: child.id,
                            draft: {
                              full_name: child.full_name,
                              birth_date: child.birth_date,
                            },
                          })
                        }
                      >
                        Editar
                      </button>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={busy || editor !== null}
                        onClick={() => setHistoryChild(child)}
                      >
                        Histórico
                      </button>
                      {statusButton(
                        'child',
                        child.id,
                        child.full_name,
                        child.is_active,
                      )}
                      {onSelectChild && family.is_active && child.is_active && (
                        <button
                          type="button"
                          className="login-button family-primary"
                          disabled={busy || editor !== null}
                          onClick={() => onSelectChild(child)}
                        >
                          Registrar entrada
                        </button>
                      )}
                    </div>
                  </article>
                ))}
                {family.children.length === 0 && (
                  <p>Nenhuma criança cadastrada.</p>
                )}
              </div>

              <div className="family-section-title family-group-heading">
                <h3>Responsáveis</h3>
                {family.is_active && (
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={busy || editor !== null}
                    onClick={() =>
                      openEditor({
                        kind: 'add-guardian',
                        draft: { ...emptyGuardian, authorized_pickup: false },
                      })
                    }
                  >
                    + Adicionar responsável
                  </button>
                )}
              </div>
              <div className="family-list">
                {family.guardians.map((guardian) => (
                  <article className="family-row" key={guardian.id}>
                    <div className="family-row-info">
                      <strong>{guardian.full_name}</strong>
                      <span>
                        {displayPhone(guardian.phone) || 'Sem telefone'}
                        {guardian.relationship
                          ? ` · ${guardian.relationship}`
                          : ''}
                      </span>
                      <span
                        className={
                          guardian.is_active && guardian.authorized_pickup
                            ? 'family-active'
                            : 'family-inactive'
                        }
                      >
                        {permissionLabel(guardian)}
                      </span>
                    </div>
                    <div className="family-actions">
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={busy || editor !== null}
                        onClick={() =>
                          openEditor({
                            kind: 'edit-guardian',
                            id: guardian.id,
                            draft: guardianDraft(guardian),
                          })
                        }
                      >
                        Editar
                      </button>
                      {family.is_active && guardian.is_active && (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busy || editor !== null}
                          onClick={() =>
                            openEditor({
                              kind: 'permissions',
                              guardian,
                              choice: guardian.authorization_mixed
                                ? ''
                                : guardian.authorized_pickup
                                  ? 'allow'
                                  : 'deny',
                              relationship: guardian.relationship ?? '',
                            })
                          }
                        >
                          Autorização
                        </button>
                      )}
                      {statusButton(
                        'guardian',
                        guardian.id,
                        guardian.full_name,
                        guardian.is_active,
                      )}
                    </div>
                  </article>
                ))}
                {family.guardians.length === 0 && (
                  <p>Nenhum responsável cadastrado.</p>
                )}
              </div>
            </section>

            {editor && (
              <section
                ref={editorRef}
                className="family-panel"
                aria-labelledby="family-editor-title"
              >
                <h2 id="family-editor-title">
                  {editor.kind === 'add-child'
                    ? 'Adicionar criança à família'
                    : editor.kind === 'edit-child'
                      ? 'Editar criança'
                      : editor.kind === 'add-guardian'
                        ? 'Adicionar responsável'
                        : editor.kind === 'edit-guardian'
                          ? 'Editar responsável'
                          : `Autorização — ${editor.guardian.full_name}`}
                </h2>
                <form className="family-form" onSubmit={submitEditor}>
                  <fieldset disabled={busy}>
                    {(editor.kind === 'add-child' ||
                      editor.kind === 'edit-child') && (
                      <>
                        {editor.kind === 'add-child' && (
                          <p>
                            Os responsáveis existentes serão vinculados
                            automaticamente, respeitando as autorizações já
                            cadastradas.
                          </p>
                        )}
                        <ChildFields
                          accessToken={accessToken}
                          childId={
                            editor.kind === 'edit-child' ? editor.id : undefined
                          }
                          draft={editor.draft}
                          onChange={(draft) => setEditor({ ...editor, draft })}
                        />
                      </>
                    )}
                    {(editor.kind === 'add-guardian' ||
                      editor.kind === 'edit-guardian') && (
                      <GuardianFields
                        draft={editor.draft}
                        includePermissions={editor.kind === 'add-guardian'}
                        onChange={(draft) => setEditor({ ...editor, draft })}
                      />
                    )}
                    {editor.kind === 'permissions' && (
                      <>
                        <p>
                          Esta alteração vale para todas as crianças da família.
                          Autorizações individuais existentes só serão alteradas
                          se você salvar.
                        </p>
                        {editor.guardian.authorization_mixed && (
                          <p className="family-warning">
                            Este responsável possui autorizações diferentes por
                            criança. Escolha explicitamente se deve autorizar ou
                            revogar a retirada de todas.
                          </p>
                        )}
                        <label className="form-field">
                          Autorização de retirada
                          <select
                            required
                            value={editor.choice}
                            onChange={(e) => {
                              const choice = e.target.value
                              if (
                                choice === '' ||
                                choice === 'allow' ||
                                choice === 'deny'
                              )
                                setEditor({ ...editor, choice })
                            }}
                          >
                            <option value="">Selecione a autorização</option>
                            <option value="allow">
                              Autorizar todas as crianças
                            </option>
                            <option value="deny">
                              Não autorizar nenhuma criança
                            </option>
                          </select>
                        </label>
                        <label className="form-field">
                          Parentesco (opcional)
                          <input
                            value={editor.relationship}
                            onChange={(e) =>
                              setEditor({
                                ...editor,
                                relationship: e.target.value,
                              })
                            }
                          />
                        </label>
                      </>
                    )}
                    {error && (
                      <p role="alert" className="family-error">
                        {error}
                      </p>
                    )}
                    <div className="family-actions">
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => {
                          setEditor(null)
                          setError(null)
                        }}
                      >
                        Cancelar
                      </button>
                      <button
                        type="submit"
                        className="login-button family-primary"
                      >
                        {busy
                          ? 'Salvando...'
                          : editor.kind === 'add-child' && onSelectChild
                            ? 'Salvar e registrar entrada'
                            : 'Salvar'}
                      </button>
                    </div>
                  </fieldset>
                </form>
              </section>
            )}
          </>
        )}
      </section>
    </main>
  )
}
