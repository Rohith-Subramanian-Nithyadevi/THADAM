import { Fragment, useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import {
  createUser, listUsers, resetTotp, updateUser, ROLES, type Call, type Me, type Role, type UserPatch, type UserRow,
} from '../api'
import { PageHead } from '../ui/Info'

interface Props {
  me: Me
  onSessionEnded: () => void
}

const USERNAME = /^[A-Za-z0-9._-]{3,64}$/

type Flash = { kind: 'error'; key: string } | null
type Added = { name: string; username: string; password: string } | null

const time = (iso: string) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false })

function AccountBadge({ user }: { user: UserRow }) {
  const { t } = useTranslation()
  if (!user.is_active) return <span className="badge st-unknown">{t('users.off')}</span>
  if (user.locked) {
    return (
      <span className="badge st-down">
        {user.locked_until ? t('users.locked_until', { time: time(user.locked_until) }) : t('users.locked')}
      </span>
    )
  }
  return <span className="badge st-ok">{t('users.active')}</span>
}

export default function UsersPage({ me, onSessionEnded }: Props) {
  const { t } = useTranslation()
  const [users, setUsers] = useState<UserRow[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [flash, setFlash] = useState<Flash>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  // The one-time password stays on the page until the Admin leaves it, whatever else is opened.
  const [added, setAdded] = useState<Added>(null)

  useEffect(() => {
    void listUsers().then((r) => {
      if (r.kind === 'ok') setUsers(r.value)
      else if (r.kind === 'signed_out') onSessionEnded()
      else setLoadFailed(true)
    })
  }, [onSessionEnded])

  // Common handling for every change: session ended, known refusals, anything else.
  const handle = <T,>(r: Call<T>, onOk: (v: T) => void, known: Record<string, string> = {}) => {
    if (r.kind === 'ok') {
      setFlash(null)
      return onOk(r.value)
    }
    if (r.kind === 'signed_out') return onSessionEnded()
    const key = r.kind === 'error' && r.detail && known[r.detail] ? known[r.detail] : 'users.err_save'
    setFlash({ kind: 'error', key })
  }

  const replace = (row: UserRow) => setUsers((list) => (list ?? []).map((u) => (u.id === row.id ? row : u)))

  const patch = async (id: string, change: UserPatch) =>
    handle(await updateUser(id, change), replace, { cannot_lock_yourself_out: 'users.err_self' })

  return (
    <>
      <PageHead title={t('users.title')} info={[t('users.what'), t('users.next'), t('users.change_hint')]}>
        {users && !adding && <button type="button" className="act" onClick={() => { setAdding(true); setEditing(null) }}>{t('users.add_title')}</button>}
      </PageHead>

      {flash && <p className="err" role="alert">{t(flash.key)}</p>}
      {users === null && !loadFailed && <p>{t('users.loading')}</p>}
      {loadFailed && <p className="err" role="alert">{t('users.err_load')}</p>}

      {users && (
        <div className="users">
          {added && (
            <div className="done" role="status" aria-label={t('users.result_label')}>
              {t('users.added', { name: added.name, username: added.username })}{' '}
              <b className="otp">{added.password}</b> {t('users.added_after')}
            </div>
          )}
          {adding && <AddPanel
            onClose={() => setAdding(false)}
            onAdd={async (input) => {
              let ok = false
              handle(await createUser(input), (created) => {
                ok = true
                const { temporary_password, ...row } = created
                setUsers((list) => [...(list ?? []), row].sort((a, b) => a.username.localeCompare(b.username)))
                setAdded({ name: row.display_name, username: row.username, password: temporary_password })
              }, { username_taken: 'users.err_taken' })
              return ok
            }}
            onInvalid={(key) => setFlash({ kind: 'error', key })}
          />}
          <div className="box list">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t('users.col_name')}</th>
                  <th scope="col">{t('users.col_username')}</th>
                  <th scope="col">{t('users.col_role')}</th>
                  <th scope="col">{t('users.col_account')}</th>
                  <th scope="col">{t('users.col_code')}</th>
                  <th scope="col"><span className="sr-only">{t('users.col_actions')}</span></th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <Fragment key={u.id}>
                  <tr className={editing === u.id ? 'openrow' : undefined}>
                    <td className="nm">{u.display_name}</td>
                    <td>{u.username}</td>
                    <td>{t(`roles.${u.role}`)}</td>
                    <td><AccountBadge user={u} /></td>
                    <td>{u.totp_enrolled ? t('users.set') : t('users.notset')}</td>
                    <td className="acts">
                      {u.locked && u.is_active && (
                        <button type="button" className="mini" onClick={() => void patch(u.id, { unlock: true })}>
                          {t('users.unlock')}
                        </button>
                      )}
                      <button type="button" className="mini" aria-expanded={editing === u.id}
                        onClick={() => { setEditing(editing === u.id ? null : u.id); setAdding(false) }}>
                        {t('users.change')}
                      </button>
                    </td>
                  </tr>
                  {editing === u.id && (
                    <tr className="editrow"><td colSpan={6}>
                      <EditPanel user={u} isSelf={u.id === me.id} onClose={() => setEditing(null)}
                        onPatch={(change) => patch(u.id, change)}
                        onReset={async () => handle(await resetTotp(u.id), replace)} />
                    </td></tr>
                  )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  )
}

function EditPanel({ user, isSelf, onClose, onPatch, onReset }: {
  user: UserRow
  isSelf: boolean
  onClose: () => void
  onPatch: (change: UserPatch) => Promise<void>
  onReset: () => Promise<void>
}) {
  const { t } = useTranslation()
  const [name, setName] = useState(user.display_name)
  const [role, setRole] = useState<Role>(user.role)
  const title = t('users.change_title', { name: user.display_name })

  const save = async (e: FormEvent) => {
    e.preventDefault()
    const change: UserPatch = {}
    if (name.trim() && name.trim() !== user.display_name) change.display_name = name.trim()
    if (role !== user.role) {
      if (!window.confirm(t('users.confirm_role'))) return
      change.role = role
    }
    if (Object.keys(change).length) await onPatch(change)
  }

  return (
    <section aria-label={title}>
      <form onSubmit={(e) => void save(e)} noValidate>
        <div className="addrow edit">
          <div>
            <label htmlFor="ed-name">{t('users.name')}</label>
            <input id="ed-name" className="field" autoFocus value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <label htmlFor="ed-role">{t('users.role')}</label>
            <select id="ed-role" className="field" value={role} disabled={isSelf}
              onChange={(e) => setRole(e.target.value as Role)}>
              {ROLES.map((r) => <option key={r} value={r}>{t(`roles.${r}`)}</option>)}
            </select>
          </div>
          <button className="act" type="submit">{t('users.save')}</button>
        </div>
        <div className="actions">
          {!isSelf && user.is_active && (
            <button type="button" className="plain" onClick={() => {
              if (window.confirm(t('users.confirm_off'))) void onPatch({ is_active: false })
            }}>{t('users.turn_off')}</button>
          )}
          {!user.is_active && (
            <button type="button" className="plain" onClick={() => void onPatch({ is_active: true })}>
              {t('users.turn_on')}
            </button>
          )}
          <button type="button" className="plain" onClick={() => {
            if (window.confirm(t('users.confirm_reset'))) void onReset()
          }}>{t('users.reset')}</button>
          <button type="button" className="linkish" onClick={onClose}>{t('users.close')}</button>
        </div>
      </form>
    </section>
  )
}

function AddPanel({ onAdd, onInvalid, onClose }: {
  onClose: () => void
  onAdd: (input: { display_name: string; username: string; role: Role }) => Promise<boolean>
  onInvalid: (key: string) => void
}) {
  const { t } = useTranslation()
  const [name, setName] = useState('')
  const [username, setUsername] = useState('')
  const [role, setRole] = useState<Role>('analyst')
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    if (!name.trim() || !username.trim()) return onInvalid('users.err_fill')
    if (!USERNAME.test(username.trim())) return onInvalid('users.err_username')
    setBusy(true)
    const ok = await onAdd({ display_name: name.trim(), username: username.trim(), role })
    setBusy(false)
    if (ok) {
      setName('')
      setUsername('')
      setRole('analyst')
    }
  }

  return (
    <section className="box panel" aria-labelledby="add-title">
      <h2 id="add-title">{t('users.add_title')}</h2>
      <form className="body" onSubmit={(e) => void submit(e)} noValidate>
        <div className="addrow">
          <div>
            <label htmlFor="add-name">{t('users.name')}</label>
            <input id="add-name" className="field" autoFocus value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <label htmlFor="add-user">{t('auth.username')}</label>
            <input id="add-user" className="field" value={username} maxLength={64} autoComplete="off"
              onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div>
            <label htmlFor="add-role">{t('users.role')}</label>
            <select id="add-role" className="field" value={role} onChange={(e) => setRole(e.target.value as Role)}>
              {ROLES.map((r) => <option key={r} value={r}>{t(`roles.${r}`)}</option>)}
            </select>
          </div>
          <span className="rowacts">
            <button className="act" type="submit" aria-disabled={busy}>{t('users.add_button')}</button>
            <button type="button" className="linkish" onClick={onClose}>{t('users.close')}</button>
          </span>
        </div>
      </form>
    </section>
  )
}
