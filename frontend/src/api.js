export const token = {
  get: () => localStorage.getItem('qp_token'),
  set: (v) => (v ? localStorage.setItem('qp_token', v) : localStorage.removeItem('qp_token')),
}

// how many requests are running; the top progress bar listens to this
let inflight = 0
const watchers = new Set()
const tell = () => watchers.forEach((fn) => fn(inflight))
export const onBusy = (fn) => { watchers.add(fn); return () => watchers.delete(fn) }

export async function api(path, opts) {
  inflight += 1
  tell()
  try { return await send(path, opts) } finally { inflight -= 1; tell() }
}

async function send(path, { method = 'GET', body, auth } = {}) {
  const bearer = auth ?? token.get()
  const res = await fetch('/api' + path, {
    method,
    headers: {
      ...(body ? { 'Content-Type': 'application/json' } : {}),
      ...(bearer ? { Authorization: `Bearer ${bearer}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    if (res.status === 401 && path !== '/auth/login' && auth === undefined) {
      token.set(null)
      location.assign('/')
    }
    const d = data?.detail
    const error = new Error(Array.isArray(d)
      ? d.map((e) => `${e.loc.at(-1)}: ${e.msg}`).join(', ')
      : d || `Request failed (${res.status})`)
    error.status = res.status
    throw error
  }
  return data
}

export const rs = (n) => 'Rs ' + Number(n || 0).toLocaleString('en-PK')
export const fmtDate = (d) =>
  d ? new Date(d.slice(0, 10) + 'T00:00:00').toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '—'
export const iso = (d = new Date()) =>
  new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10)

export function downloadCsv(name, rows) {
  if (!rows.length) return
  const keys = Object.keys(rows[0])
  const esc = (v) => {
    let s = String(v ?? '')
    if (/^[=+\-@]/.test(s)) s = "'" + s // stop spreadsheet formula injection
    return `"${s.replaceAll('"', '""')}"`
  }
  const csv = [keys.join(','), ...rows.map((r) => keys.map((k) => esc(r[k])).join(','))].join('\n')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv' }))
  a.download = name + '.csv'
  a.click()
  URL.revokeObjectURL(a.href)
}

export const toBase64 = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader()
  reader.onload = () => resolve(String(reader.result).split(',')[1])
  reader.onerror = () => reject(new Error('Could not read the file'))
  reader.readAsDataURL(file)
})

/** Downloads a protected file (the sign-in token cannot go in a normal link). */
export async function fetchBlob(path) {
  const res = await fetch('/api' + path, { headers: { Authorization: `Bearer ${token.get()}` } })
  if (!res.ok) throw new Error('Could not download the file')
  return res.blob()
}

export async function saveFile(path, name) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(await fetchBlob(path))
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 5000)
}
