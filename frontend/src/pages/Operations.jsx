import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, downloadCsv, fmtDate, iso, rs } from '../api'
import { Badge, Card, Form, Head, Loading, Modal, Stat, Table, useApp, useData } from '../ui'
import Receipt from './Receipt'

const monthStart = () => iso().slice(0, 8) + '01'
const monthEnd = () => { const d = new Date(); return iso(new Date(d.getFullYear(), d.getMonth() + 1, 0)) }

export function Scheduler() {
  const { bq } = useApp()
  const go = useNavigate()
  const [view, setView] = useState('month')
  const [month, setMonth] = useState(iso().slice(0, 7))
  const [y, m] = month.split('-').map(Number)
  const last = new Date(y, m, 0).getDate()
  const query = view === 'month' ? `start=${month}-01&end=${month}-${last}`
    : view === 'today' ? `start=${iso()}&end=${iso()}` : 'view=overdue'
  const [rows] = useData(`/installments?${query}&${bq}`)
  const [day, setDay] = useState('')
  const perDay = {}
  rows?.forEach((r) => { perDay[r.due_date] = (perDay[r.due_date] || 0) + r.balance })
  const counts = {}
  rows?.forEach((r) => { counts[r.due_date] = (counts[r.due_date] || 0) + 1 })
  const blanks = (new Date(y, m - 1, 1).getDay() + 6) % 7
  const shown = view === 'month' && day ? rows?.filter((r) => r.due_date === day) : rows

  return (
    <>
      <Head title="Installment Scheduler" sub="Calendar of every due date">
        <div className="tabs">
          {[['month', 'Calendar'], ['today', 'Due today'], ['overdue', 'Overdue']].map(([k, l]) => (
            <button key={k} className={view === k ? 'on' : ''} onClick={() => { setView(k); setDay('') }}>{l}</button>
          ))}
        </div>
        {view === 'month' && <input type="month" aria-label="Month" value={month} onChange={(e) => { if (e.target.value) { setMonth(e.target.value); setDay('') } }} />}
      </Head>
      {view === 'month' && (
        <Card>
          <div className="calendar">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <b key={d}>{d}</b>)}
            {Array.from({ length: blanks }, (_, i) => <span key={'b' + i} />)}
            {Array.from({ length: last }, (_, i) => {
              const d = `${month}-${String(i + 1).padStart(2, '0')}`
              const has = counts[d]
              return (
                <button key={d} onClick={() => setDay(day === d ? '' : d)}
                  className={[has ? 'has' : '', d === iso() ? 'today' : '', d === day ? 'sel' : '',
                    has && perDay[d] === 0 ? 'clear' : d < iso() && perDay[d] > 0 ? 'late' : ''].join(' ')}>
                  <span>{i + 1}</span>
                  {has && <><strong>{rs(perDay[d])}</strong><small>{has} due</small></>}
                </button>
              )
            })}
          </div>
        </Card>
      )}
      <Card title={day ? 'Due on ' + fmtDate(day) : 'Installments'}
        extra={<button className="btn ghost sm" onClick={() => downloadCsv('installments', (shown || []).map((r) => ({
          contract: r.contract_number, customer: r.customer, phone: r.phone, branch: r.branch, due: r.due_date, balance: r.balance, status: r.status })))}>Export CSV</button>}>
        <Table rows={shown} onRow={(r) => go('/contracts/' + r.contract_id)} columns={[
          ['Due date', (r) => fmtDate(r.due_date)], ['Customer', (r) => <>{r.customer}<small>{r.phone}</small></>],
          ['Contract', (r) => <>{r.contract_number}<small>{r.item}</small></>], ['#', (r) => r.seq],
          ['Balance', (r) => <b>{rs(r.balance)}</b>], ['Branch', (r) => r.branch], ['Status', (r) => <Badge v={r.status} />]]} />
      </Card>
    </>
  )
}

export function Payments() {
  const { bq } = useApp()
  const [start, setStart] = useState(monthStart())
  const [end, setEnd] = useState(monthEnd())
  const [rows] = useData(`/payments?start=${start}&end=${end}&${bq}`)
  const [receipt, setReceipt] = useState(null)
  const total = rows?.filter((r) => !r.voided && r.kind !== 'opening').reduce((s, r) => s + r.amount, 0)
  return (
    <>
      <Head title="Payments" sub={`Total in range: ${rs(total)}`}>
        <input type="date" aria-label="From" value={start} onChange={(e) => setStart(e.target.value)} />
        <input type="date" aria-label="To" value={end} onChange={(e) => setEnd(e.target.value)} />
        <button className="btn ghost" onClick={() => downloadCsv('payments', (rows || []).map((r) => ({
          receipt: r.receipt_no, date: r.paid_on, customer: r.customer, contract: r.contract_number, method: r.method,
          amount: r.amount, branch: r.branch, voided: r.voided })))}>Export CSV</button>
      </Head>
      <Card>
        <Table rows={rows} onRow={setReceipt} columns={[
          ['Receipt', (r) => <b>{r.receipt_no}</b>], ['Date', (r) => fmtDate(r.paid_on)],
          ['Customer', (r) => r.customer], ['Contract', (r) => r.contract_number], ['Method', (r) => r.method],
          ['Amount', (r) => (r.voided ? <s>{rs(r.amount)}</s> : <b>{rs(r.amount)}</b>)],
          ['By', (r) => r.received_by_name], ['Branch', (r) => r.branch]]} />
      </Card>
      {receipt && <Receipt p={receipt} onClose={() => setReceipt(null)} />}
    </>
  )
}

export function Reminders() {
  const { bq, toast } = useApp()
  const [status, setStatus] = useState('pending')
  const [rows, reload] = useData(`/reminders?status=${status}&${bq}`)
  const [busy, setBusy] = useState(false)
  const act = async (url, msg) => {
    try { const r = await api(url, { method: 'POST' }); toast(typeof msg === 'function' ? msg(r) : msg) }
    catch (e) { toast(e.message, 'err') }
    reload()
  }
  return (
    <>
      <Head title="Auto Reminders" sub="Queued automatically: before due date, on due date and while overdue">
        <div className="tabs">
          {['pending', 'sent', 'failed', 'skipped'].map((s) => (
            <button key={s} className={status === s ? 'on' : ''} onClick={() => setStatus(s)}>{s}</button>
          ))}
        </div>
        <button className="btn" disabled={busy} onClick={async () => {
          setBusy(true)
          await act('/reminders/run', (r) => `Queued ${r.queued}, sent ${r.sent}, late fees ${r.late_fees}`)
          setBusy(false)
        }}>⟳ Run now</button>
      </Head>
      <Card>
        <Table rows={rows} empty={`No ${status} reminders.`} columns={[
          ['Customer', (r) => <><b>{r.customer}</b><small>{r.phone}</small></>],
          ['Type', (r) => <Badge v={r.kind} />], ['Message', (r) => <div className="msg">{r.message}{r.error && <small className="bad">{r.error}</small>}</div>],
          ['Status', (r) => <Badge v={r.status} />],
          ['Actions', (r) => r.status !== 'sent' && r.status !== 'skipped' && (
            <div className="row">
              <a className="btn sm wa" href={r.wa_link} target="_blank" rel="noreferrer">WhatsApp</a>
              <button className="btn ghost sm" onClick={() => act(`/reminders/${r.id}/send`, 'Sent')}>Send via API</button>
              <button className="btn ghost sm" onClick={() => act(`/reminders/${r.id}/mark-sent`, 'Marked as sent')}>Mark sent</button>
            </div>)]]} />
      </Card>
    </>
  )
}

export function Expenses() {
  const { bq, branches, branch, toast, user } = useApp()
  const [rows, reload] = useData('/expenses?' + bq)
  const [open, setOpen] = useState(false)
  return (
    <>
      <Head title="Expenses" sub="Branch cash-out entries">
        <button className="btn" onClick={() => setOpen(true)}>✚ Add expense</button>
      </Head>
      <Card>
        <Table rows={rows} columns={[
          ['Date', (r) => fmtDate(r.spent_on)], ['Category', (r) => r.category], ['Note', (r) => r.note || '—'],
          ['Branch', (r) => r.branch], ['Amount', (r) => <b>{rs(r.amount)}</b>]]} />
      </Card>
      {open && (
        <Modal title="Add expense" onClose={() => setOpen(false)}>
          <Form initial={{ spent_on: iso(), branch_id: user.branch_id || branch || branches[0]?.id }}
            fields={[['branch_id', 'Branch', 'select', branches.map((b) => [b.id, b.name])], ['category', 'Category'],
              ['amount', 'Amount (Rs)', 'number'], ['spent_on', 'Date', 'date'], ['note', 'Note', 'text', null, { required: false }]]}
            submit={async (body) => { await api('/expenses', { method: 'POST', body }); toast('Expense saved'); setOpen(false); reload() }} />
        </Modal>
      )}
    </>
  )
}

export function Reports() {
  const { bq } = useApp()
  const [start, setStart] = useState(monthStart())
  const [end, setEnd] = useState(monthEnd())
  const [d] = useData(`/reports?start=${start || monthStart()}&end=${end || monthEnd()}&${bq}`)
  if (!d) return <Loading />
  return (
    <>
      <Head title="Reports" sub="Cash position, branch performance and defaulters">
        <input type="date" aria-label="From" value={start} onChange={(e) => setStart(e.target.value)} />
        <input type="date" aria-label="To" value={end} onChange={(e) => setEnd(e.target.value)} />
        <button className="btn ghost" onClick={() => print()}>Print</button>
      </Head>
      <div className="stats">
        <Stat label="Collected" value={rs(d.collected)} hint={Object.entries(d.methods).map(([k, v]) => `${k} ${rs(v)}`).join(' · ')} tone="green" />
        <Stat label="Expenses" value={rs(d.expenses)} hint="In selected dates" tone="red" />
        <Stat label="Refunds" value={rs(d.refunds)} hint="Approved returns" tone="red" />
        <Stat label="Net cash" value={rs(d.net_cash)} hint="Collected − expenses − refunds" tone="cyan" />
        <Stat label="New sales" value={rs(d.sales_value)} hint={`${d.sales_count} contracts`} />
      </div>
      <Card title="Branch performance" extra={<button className="btn ghost sm" onClick={() => downloadCsv('branches', d.branches)}>Export CSV</button>}>
        <Table rows={d.branches} search={false} size={50} columns={[
          ['Branch', (r) => r.branch], ['Sales', (r) => rs(r.sales)], ['Collected', (r) => rs(r.collected)],
          ['Expenses', (r) => rs(r.expenses)], ['Refunds', (r) => rs(r.refunds)], ['Outstanding (now)', (r) => rs(r.outstanding)]]} />
      </Card>
      <Card title="Defaulter list (as of today)" extra={<button className="btn ghost sm" onClick={() => downloadCsv('defaulters', d.defaulters)}>Export CSV</button>}>
        <Table rows={d.defaulters} empty="No defaulters. 🎉" columns={[
          ['Customer', (r) => <><b>{r.customer}</b><small>{r.cnic}</small></>], ['Phone', (r) => r.phone],
          ['Late installments', (r) => r.installments], ['Oldest (days)', (r) => r.days],
          ['Amount', (r) => <b className="bad">{rs(r.amount)}</b>],
          ['Guarantor', (r) => <>{r.guarantor || '—'}<small>{r.guarantor_phone}</small></>], ['Branch', (r) => r.branch]]} />
      </Card>
    </>
  )
}
