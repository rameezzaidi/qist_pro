import { useState } from 'react'
import { api, fmtDate, iso, rs } from '../api'
import { Badge, Card, Form, Head, Loading, Modal, Select2, Stat, Table, useApp, useData } from '../ui'
import Receipt from './Receipt'

const opt = { required: false }
const OUTCOMES = [['promised', 'Promised to pay'], ['paid', 'Paid'], ['not_available', 'Not available'], ['refused', 'Refused'], ['wrong_address', 'Wrong address'], ['other', 'Other']]

const locate = () => new Promise((resolve) => {
  if (!navigator.geolocation) return resolve({})
  navigator.geolocation.getCurrentPosition((p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude }), () => resolve({}), { timeout: 6000 })
})

function VisitForm({ url, onDone, gps }) {
  const { toast } = useApp()
  return <Form label="Save follow-up" initial={{ kind: gps ? 'visit' : 'call', outcome: 'promised' }}
    fields={[['kind', 'Type', 'select', [['call', 'Phone call'], ['visit', 'Visit'], ['message', 'Message']]],
      ['outcome', 'Result', 'select', OUTCOMES], ['promise_date', 'Promise date', 'date', null, opt],
      ['promise_amount', 'Promised amount', 'number', null, opt], ['note', 'Note', 'textarea', null, opt]]}
    submit={async (b) => {
      const where = gps && b.kind === 'visit' ? await locate() : {}
      await api(url, { method: 'POST', body: { ...b, ...where, promise_date: b.promise_date || null } })
      toast('Follow-up saved'); onDone()
    }} />
}

const Visits = ({ rows }) => !rows?.length ? <p className="muted">No follow-up yet.</p> : (
  <ul className="timeline">
    {rows.map((v) => (
      <li key={v.id}><b>{v.by}</b> <small>{v.at.slice(0, 16).replace('T', ' ')} · {v.kind}</small>
        <div><Badge v={v.outcome} /> {v.note}{v.promise_date && ` — promised ${fmtDate(v.promise_date)}`}
          {v.lat && <> · <a href={`https://maps.google.com/?q=${v.lat},${v.lng}`} target="_blank" rel="noreferrer">location</a></>}</div></li>
    ))}
  </ul>
)

export function Defaulters() {
  const { bq, user, toast } = useApp()
  const [rows, reload] = useData('/defaulters?' + bq)
  const [staff] = useData(user.role === 'admin' ? '/users' : '/staff')
  const [modal, setModal] = useState(null)
  const admin = user.role === 'admin'
  const officers = (branchId) => (staff || []).filter((s) => s.role === 'recovery' && s.active && s.branch_id === branchId)
  const assign = async (r, value) => {
    try { await api(`/customers/${r.id}/officer`, { method: 'PUT', body: { officer_id: Number(value) || null } }); toast('Officer assigned'); reload() }
    catch (e) { toast(e.message, 'err') }
  }
  return (
    <>
      <Head title="Defaulters & Recovery" sub={`${rows?.length ?? 0} customers · ${rs(rows?.reduce((s, r) => s + r.overdue, 0))} overdue`} />
      <Card>
        <Table rows={rows} empty="No defaulters. 🎉" columns={[
          ['Customer', (r) => <><b>{r.name}</b>{r.blacklisted && <> <Badge v="blacklisted" /></>}<small>{r.phone} · {r.branch}</small></>],
          ['Overdue', (r) => <><b className="bad">{rs(r.overdue)}</b><small>{r.days} days</small></>],
          ['Guarantor', (r) => <>{r.guarantor_name || '—'}<small>{r.guarantor_phone}</small></>],
          ['Last follow-up', (r) => <div className="msg">{r.last_note || '—'}{r.promise_date && <small className={r.broken_promise ? 'bad' : ''}>Promise {fmtDate(r.promise_date)}{r.broken_promise && ' — broken'}</small>}</div>],
          ['Officer', (r) => admin ? (
            <Select2 small label="Recovery officer" value={r.officer_id || ''} onChange={(v) => assign(r, v)}
              options={[['', 'Not assigned'], ...officers(r.branch_id).map((o) => [o.id, o.name])]} />) : r.officer || '—'],
          ['', (r) => (
            <div className="row">
              <button className="btn sm" onClick={() => setModal({ type: 'follow', r })}>Follow-up</button>
              {admin && <button className="btn ghost sm danger" onClick={() => setModal({ type: 'black', r })}>{r.blacklisted ? 'Unblock' : 'Blacklist'}</button>}
            </div>)]]} />
      </Card>
      {modal?.type === 'follow' && <FollowUp r={modal.r} onClose={() => { setModal(null); reload() }} />}
      {modal?.type === 'black' && (
        <Modal title={(modal.r.blacklisted ? 'Remove from blacklist — ' : 'Blacklist — ') + modal.r.name} onClose={() => setModal(null)}>
          <Form label={modal.r.blacklisted ? 'Remove from blacklist' : 'Blacklist customer'}
            fields={modal.r.blacklisted ? [['reason', 'Note', 'text', null, opt]] : [['reason', 'Reason', 'textarea']]}
            submit={async (b) => {
              await api(`/customers/${modal.r.id}/blacklist`, { method: 'PUT', body: { blacklisted: !modal.r.blacklisted, reason: b.reason } })
              toast('Saved'); setModal(null); reload()
            }} />
        </Modal>
      )}
    </>
  )
}

function FollowUp({ r, onClose }) {
  const [rows, reload] = useData(`/customers/${r.id}/visits`)
  return (
    <Modal wide title={'Follow-up — ' + r.name} onClose={onClose}>
      <Visits rows={rows} />
      <VisitForm key={rows?.length} url={`/customers/${r.id}/visits`} onDone={reload} />
    </Modal>
  )
}

/** Recovery officer's screen, designed for a phone. */
export function Field() {
  const { user } = useApp()
  const [d, reload] = useData('/field/today')
  const [open, setOpen] = useState(null)
  if (!d) return <Loading />
  if (open) return <FieldCustomer id={open} onBack={() => { setOpen(null); reload() }} />
  return (
    <div className="field">
      <Head title={`Salam, ${user.name.split(' ')[0]}`} sub={fmtDate(iso())} />
      <div className="stats">
        <Stat label="Collected today" value={rs(d.collected)} hint={`${d.receipts.length} receipts — hand this cash to the branch`} tone="green" />
        <Stat label="To recover" value={rs(d.cases.reduce((s, c) => s + c.overdue + c.due_today, 0))} hint={`${d.cases.length} assigned customers`} tone="red" />
      </div>
      {!d.cases.length && <Card><p>No customer is assigned to you yet.</p></Card>}
      {d.cases.map((c) => (
        <button key={c.id} className="card case" onClick={() => setOpen(c.id)}>
          <span><b>{c.name}</b><small>{c.address || c.phone}</small>{c.promise_date && <small className={c.broken_promise ? 'bad' : ''}>Promise: {fmtDate(c.promise_date)}</small>}</span>
          <span><b className={c.overdue ? 'bad' : ''}>{rs(c.overdue + c.due_today)}</b><small>{c.days ? c.days + ' days late' : c.due_today ? 'due today' : 'on time'}</small></span>
        </button>
      ))}
    </div>
  )
}

function FieldCustomer({ id, onBack }) {
  const { toast, ask } = useApp()
  const [c, reload] = useData('/field/customers/' + id)
  const [receipt, setReceipt] = useState(null)
  if (!c) return <Loading />
  return (
    <div className="field">
      <Head title={c.name} sub={c.address}><button className="btn ghost" onClick={onBack}>← Back</button></Head>
      <div className="row">
        <a className="btn" href={'tel:' + c.phone}>☏ Call</a>
        {c.address && <a className="btn ghost" href={'https://maps.google.com/?q=' + encodeURIComponent(c.address)} target="_blank" rel="noreferrer">⌖ Map</a>}
        {c.guarantor_phone && <a className="btn ghost" href={'tel:' + c.guarantor_phone}>Call guarantor</a>}
      </div>
      {c.contracts.map((x) => (
        <Card key={x.id} title={`${x.item} · ${x.number}`} extra={<b>{rs(x.outstanding)}</b>}>
          {x.installments.map((i) => <div key={i.id} className="line"><span>{fmtDate(i.due_date)} <Badge v={i.status} /></span><b>{rs(i.balance)}</b></div>)}
          <Form label="Collect cash" initial={{ amount: x.installments[0]?.balance }} fields={[['amount', 'Amount received (Rs)', 'number']]}
            submit={async (b) => {
              if (!await ask(`${rs(b.amount)} will be recorded as cash received from ${c.name}.`, { title: 'Collect this cash?', tone: 'ok', ok: 'Yes, collected' })) return
              const p = await api('/field/collect', { method: 'POST', body: { contract_id: x.id, amount: b.amount, ...(await locate()) } })
              toast('Payment saved'); setReceipt(p); reload()
            }} />
        </Card>
      ))}
      <Card title="Visit / call result"><VisitForm key={c.visits.length} gps url={`/field/customers/${id}/visits`} onDone={reload} /></Card>
      <Card title="History"><Visits rows={c.visits} /></Card>
      {receipt && <Receipt p={receipt} onClose={() => setReceipt(null)} />}
    </div>
  )
}
