import { createPortal } from 'react-dom'
import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api } from './api'

export const App = createContext(null)
export const useApp = () => useContext(App)

/** Loads a GET endpoint; reload() refreshes it. */
export function useData(path) {
  const { toast } = useApp()
  const [data, setData] = useState(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let live = true
    api(path).then((d) => live && setData(d)).catch((e) => live && toast(e.message, 'err'))
    return () => { live = false }
  }, [path, tick, toast])
  return [data, useCallback(() => setTick((t) => t + 1), [])]
}

export const Loading = () => <div className="loading"><span /><span /><span /></div>

export function Head({ title, sub, children }) {
  return (
    <header className="head">
      <div><h1>{title}</h1>{sub && <p>{sub}</p>}</div>
      <div className="actions">{children}</div>
    </header>
  )
}

export function Card({ title, extra, children, className = '' }) {
  return (
    <section className={'card ' + className}>
      {(title || extra) && <div className="card-head"><h3>{title}</h3>{extra}</div>}
      {children}
    </section>
  )
}

export const Stat = ({ label, value, hint, tone = 'violet' }) => (
  <div className={'stat ' + tone}>
    <span>{label}</span><strong>{value}</strong><small>{hint}</small>
  </div>
)

export const Badge = ({ v }) => <span className={'badge ' + v}>{v.replaceAll('_', ' ')}</span>

export function Modal({ title, onClose, children, wide }) {
  useEffect(() => {
    const esc = (e) => e.key === 'Escape' && onClose()
    addEventListener('keydown', esc)
    return () => removeEventListener('keydown', esc)
  }, [onClose])
  // outside .shell, so that printing can hide the app and keep only the dialog
  return createPortal(
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={'modal' + (wide ? ' wide' : '')} role="dialog" aria-label={title}>
        <div className="card-head"><h3>{title}</h3><button className="icon-btn" onClick={onClose} aria-label="Close">✕</button></div>
        {children}
      </div>
    </div>,
    document.body,
  )
}

/**
 * fields: [name, label, type, options]; options = [[value,label]] for select.
 * Add {required:false} as 5th item to make a field optional.
 */
export function Form({ fields, initial = {}, submit, label = 'Save', onChange, derive, children }) {
  const { toast } = useApp()
  const [busy, setBusy] = useState(false)
  const [v, setV] = useState(() =>
    Object.fromEntries(fields.map(([n, , t, o]) => [n, initial[n] ?? (t === 'checkbox' ? false : t === 'select' ? o?.[0]?.[0] ?? '' : '')])))
  useEffect(() => { onChange?.(v) }, [v]) // eslint-disable-line

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const out = { ...v }
      for (const [n, , t] of fields) if (t === 'number') out[n] = Number(out[n] || 0)
      await submit(out)
    } catch (err) { toast(err.message, 'err') }
    setBusy(false)
  }

  return (
    <form onSubmit={save} className="form">
      {fields.map(([name, text, type = 'text', options, extra = {}]) => {
        const required = extra.required !== false && type !== 'checkbox'
        const set = (val) => setV((s) => ({ ...s, [name]: val, ...derive?.(name, val, s) }))
        const props = { id: name, name, value: v[name] ?? '', required, onChange: (e) => set(e.target.value) }
        return (
          <label key={name} className={type === 'textarea' ? 'full' : type === 'checkbox' ? 'check' : ''}>
            <span>{text}</span>
            {type === 'select' ? (
              <select {...props}>{options.map(([val, l]) => <option key={val} value={val}>{l}</option>)}</select>
            ) : type === 'textarea' ? <textarea rows={2} {...props} />
              : type === 'checkbox' ? <input type="checkbox" checked={!!v[name]} onChange={(e) => set(e.target.checked)} />
              : <input type={type} min={type === 'number' ? 0 : undefined} step={extra.step} readOnly={extra.readOnly} {...props} />}
          </label>
        )
      })}
      {children}
      <div className="full form-foot"><button className="btn" disabled={busy}>{busy ? 'Saving…' : label}</button></div>
    </form>
  )
}

/** columns: [header, render(row), csvValue?] */
export function Table({ rows, columns, onRow, empty = 'Nothing here yet.', search = true, size = 10 }) {
  const [q, setQ] = useState('')
  const [page, setPage] = useState(0)
  if (!rows) return <Loading />
  const found = q ? rows.filter((r) => JSON.stringify(Object.values(r)).toLowerCase().includes(q.toLowerCase())) : rows
  const pages = Math.max(1, Math.ceil(found.length / size))
  const at = Math.min(page, pages - 1)
  return (
    <>
      {search && rows.length > 0 && (
        <input className="search" placeholder="Search this list…" value={q}
          onChange={(e) => { setQ(e.target.value); setPage(0) }} />
      )}
      <div className="table-wrap">
        <table>
          <thead><tr>{columns.map(([h]) => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>
            {found.slice(at * size, at * size + size).map((r, i) => (
              <tr key={r.id ?? i} onClick={onRow ? () => onRow(r) : undefined} className={onRow ? 'click' : ''}>
                {columns.map(([h, render]) => <td key={h}>{render(r)}</td>)}
              </tr>
            ))}
            {!found.length && <tr><td colSpan={columns.length} className="empty">{empty}</td></tr>}
          </tbody>
        </table>
      </div>
      {found.length > size && (
        <div className="pager">
          <span>{found.length} records</span>
          <button className="btn ghost sm" disabled={at === 0} onClick={() => setPage(at - 1)}>Previous</button>
          <b>{at + 1} / {pages}</b>
          <button className="btn ghost sm" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>Next</button>
        </div>
      )}
    </>
  )
}
