import { createPortal } from 'react-dom'
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api, onBusy } from './api'

export const App = createContext(null)
export const useApp = () => useContext(App)

/** Loads a GET endpoint; reload() refreshes it. */
export function useData(path) {
  const { toast } = useApp()
  const [data, setData] = useState(null)
  const [tick, setTick] = useState(0)
  const last = useRef(path)
  useEffect(() => {
    let live = true
    if (last.current !== path) { last.current = path; setData(null) } // new filter or page: show the loader, not old rows
    api(path).then((d) => live && setData(d)).catch((e) => live && toast(e.message, 'err'))
    return () => { live = false }
  }, [path, tick, toast])
  return [data, useCallback(() => setTick((t) => t + 1), [])]
}

export const Loading = ({ text = 'Loading data' }) => (
  <div className="loading" role="status" aria-live="polite">
    <div className="orbit"><i /><i /><i /><b>Q</b></div>
    <p>{text}<span className="dots"><u>.</u><u>.</u><u>.</u></span></p>
    <div className="bar"><i /></div>
  </div>
)

/** Thin bar at the top of the screen while any request is running. */
export function TopBar() {
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    let timer
    const off = onBusy((n) => {
      clearTimeout(timer)
      if (n > 0) timer = setTimeout(() => setBusy(true), 120) // quick requests do not flash the bar
      else setBusy(false)
    })
    return () => { off(); clearTimeout(timer) }
  }, [])
  return <div className={'topload' + (busy ? ' on' : '')}><i /></div>
}

/** Grey shimmering rows shown in place of a table while its data loads. */
function Skeleton({ columns, rows = 6 }) {
  return (
    <div className="table-wrap" role="status" aria-label="Loading">
      <table className="skeleton">
        <thead><tr><th className="no">#</th>{columns.map(([h]) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{Array.from({ length: rows }, (_, i) => (
          <tr key={i}><td className="no"><span style={{ width: '60%' }} /></td>{columns.map(([h], j) => <td key={h}><span style={{ width: 40 + ((i * 7 + j * 13) % 45) + '%' }} /></td>)}</tr>
        ))}</tbody>
      </table>
      <div className="skeleton-note"><div className="orbit sm"><i /><i /><i /><b>Q</b></div><p>Loading data<span className="dots"><u>.</u><u>.</u><u>.</u></span></p><div className="bar"><i /></div></div>
    </div>
  )
}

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
 * Searchable dropdown in the style of Select2. options: [[value, label]].
 * onChange receives the chosen value (not an event).
 */
export function Select2({ value, onChange, options, id, label, placeholder = 'Select…', disabled, small }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [at, setAt] = useState(0)
  const [box, setBox] = useState(null)
  const btn = useRef(null)
  const list = useRef(null)
  const chosen = options.find(([v]) => String(v) === String(value))
  const needle = q.trim().toLowerCase()
  const shown = (needle ? options.filter(([, l]) => String(l).toLowerCase().includes(needle)) : options).slice(0, 150)
  const searchable = options.length > 6

  const place = useCallback(() => {
    const r = btn.current?.getBoundingClientRect()
    if (!r) return
    const room = innerHeight - r.bottom
    const up = room < 260 && r.top > room
    setBox({ left: r.left, width: Math.max(r.width, 180), ...(up ? { bottom: innerHeight - r.top + 4, max: r.top - 12 } : { top: r.bottom + 4, max: room - 12 }) })
  }, [])
  useLayoutEffect(() => {
    if (!open) return
    place()
    const out = (e) => !btn.current?.contains(e.target) && !list.current?.contains(e.target) && setOpen(false)
    addEventListener('resize', place); addEventListener('scroll', place, true); addEventListener('mousedown', out)
    return () => { removeEventListener('resize', place); removeEventListener('scroll', place, true); removeEventListener('mousedown', out) }
  }, [open, place])
  useEffect(() => { list.current?.querySelector('.on')?.scrollIntoView({ block: 'nearest' }) }, [at, open, box])

  const show = () => {
    if (disabled) return
    setQ('')
    setAt(Math.max(0, options.findIndex(([v]) => String(v) === String(value))))
    setOpen(true)
  }
  const pick = (v) => { onChange(String(v)); setOpen(false); btn.current?.focus() }
  const key = (e) => {
    e.nativeEvent.stopPropagation() // Escape must close only the list, not the dialog behind it
    if (e.key === 'ArrowDown') { e.preventDefault(); setAt((a) => Math.min(a + 1, shown.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setAt((a) => Math.max(a - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); shown[at] && pick(shown[at][0]) }
    else if (e.key === 'Escape') { setOpen(false); btn.current?.focus() }
    else if (e.key === 'Tab') setOpen(false)
  }

  return (
    <>
      <button type="button" id={id} ref={btn} className={'s2' + (open ? ' open' : '') + (small ? ' small' : '')} aria-label={label} aria-haspopup="listbox"
        aria-expanded={open} disabled={disabled} onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={(e) => { if (!open && ['ArrowDown', 'Enter', ' '].includes(e.key)) { e.preventDefault(); show() } }}>
        <span className={chosen ? '' : 'ph'}>{chosen ? chosen[1] : placeholder}</span><i aria-hidden>▾</i>
      </button>
      {open && box && createPortal(
        <div className="s2-drop" ref={list} style={{ left: box.left, width: box.width, top: box.top, bottom: box.bottom, maxHeight: Math.max(160, Math.min(box.max, 340)) }}>
          {searchable && <input autoFocus className="s2-search" placeholder="Search…" value={q} onKeyDown={key}
            onChange={(e) => { setQ(e.target.value); setAt(0) }} />}
          {!searchable && <span tabIndex={-1} ref={(el) => el?.focus()} onKeyDown={key} className="s2-focus" />}
          <ul role="listbox" aria-label={label}>
            {shown.map(([v, l], i) => (
              <li key={v} role="option" aria-selected={String(v) === String(value)} className={(i === at ? 'on ' : '') + (String(v) === String(value) ? 'sel' : '')}
                onMouseEnter={() => setAt(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(v)}>{l}</li>
            ))}
            {!shown.length && <li className="none">No results found</li>}
            {options.length > 150 && !needle && <li className="none">Type to find more…</li>}
          </ul>
        </div>, document.body)}
    </>
  )
}

/** Animated question box used by ask(). tone: ok | danger | info. */
export function Confirm({ q, onAnswer }) {
  const tone = q.tone || 'info'
  useEffect(() => {
    const key = (e) => e.key === 'Escape' ? onAnswer(false) : e.key === 'Enter' && onAnswer(true)
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  }, [onAnswer])
  return createPortal(
    <div className="overlay pop-bg" onMouseDown={(e) => e.target === e.currentTarget && onAnswer(false)}>
      <div className={'modal ask ' + tone} role="alertdialog" aria-label={q.title || 'Please confirm'}>
        <div className="ask-ico">{tone === 'danger' ? '!' : tone === 'ok' ? '✓' : '?'}</div>
        <h3>{q.title || 'Please confirm'}</h3>
        <p>{q.text}</p>
        <div className="ask-btns">
          <button className="btn ghost" onClick={() => onAnswer(false)}>{q.cancel || 'Cancel'}</button>
          <button className={'btn' + (tone === 'danger' ? ' bad' : '')} autoFocus onClick={() => onAnswer(true)}>{q.ok || 'Yes, continue'}</button>
        </div>
      </div>
    </div>,
    document.body,
  )
}

/**
 * fields: [name, label, type, options]; options = [[value,label]] for select.
 * Add {required:false} as 5th item to make a field optional.
 */
export function Form({ fields, initial = {}, submit, label = 'Save', onChange, derive, bind, children }) {
  const { toast } = useApp()
  const [busy, setBusy] = useState(false)
  const [v, setV] = useState(() =>
    Object.fromEntries(fields.map(([n, , t, o]) => [n, initial[n] ?? (t === 'checkbox' ? false : t === 'select' ? o?.[0]?.[0] ?? '' : '')])))
  useEffect(() => { onChange?.(v) }, [v]) // eslint-disable-line
  useEffect(() => { bind?.((patch) => setV((s) => ({ ...s, ...patch }))) }, []) // eslint-disable-line

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const out = { ...v }
      for (const [n, text, t, , extra = {}] of fields) {
        if (t === 'select' && extra.required !== false && (out[n] === '' || out[n] == null)) throw new Error(`Please choose: ${text}`)
      }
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
              <Select2 id={name} label={text} value={v[name]} options={options} onChange={set} />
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
  if (!rows) return <Skeleton columns={columns} />
  const found = q ? rows.filter((r) => JSON.stringify(Object.values(r)).toLowerCase().includes(q.toLowerCase())) : rows
  const pages = Math.max(1, Math.ceil(found.length / size))
  const at = Math.min(page, pages - 1)
  return (
    <>
      {search && rows.length > 0 && (
        <input className="search" placeholder="Search this list…" value={q}
          onChange={(e) => { setQ(e.target.value); setPage(0) }} />
      )}
      <div className="table-wrap report">
        <table className="rpt">
          <thead><tr><th className="no">#</th>{columns.map(([h]) => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>
            {found.slice(at * size, at * size + size).map((r, i) => (
              <tr key={r.id ?? i} onClick={onRow ? () => onRow(r) : undefined} className={onRow ? 'click' : ''}>
                <td className="no">{at * size + i + 1}</td>
                {columns.map(([h, render]) => <td key={h}>{render(r)}</td>)}
              </tr>
            ))}
            {!found.length && <tr><td colSpan={columns.length + 1} className="empty">{empty}</td></tr>}
          </tbody>
        </table>
        <div className="rpt-foot"><span>Records: <b>{found.length}</b>{q && ` (filtered from ${rows.length})`}</span><span>Page <b>{at + 1}</b> of <b>{pages}</b></span></div>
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
