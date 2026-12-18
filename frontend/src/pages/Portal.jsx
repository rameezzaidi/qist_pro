import { useCallback, useEffect, useState } from 'react'
import { api, fmtDate, rs } from '../api'
import { Badge, Card, Form, Loading, useApp } from '../ui'

const KEY = 'qp_portal'

/** Public page for customers: /portal */
export default function Portal() {
  const { toast } = useApp()
  const [auth, setAuth] = useState(() => sessionStorage.getItem(KEY) || '')
  const [d, setData] = useState(null)
  const out = useCallback(() => { sessionStorage.removeItem(KEY); setAuth(''); setData(null) }, [])
  const [changePin, setChangePin] = useState(false)
  const load = useCallback(() => auth && api('/portal/me', { auth }).then(setData)
    .catch((e) => {
      if (e.status === 403) return setChangePin(true) // the PIN issued by the shop must be replaced first
      toast(e.message, 'err'); if (e.status === 401) out()
    }), [auth, toast, out])
  useEffect(() => { load() }, [load])

  if (!auth) {
    return (
      <div className="portal">
        <div className="logo big"><i>Q</i> QistPro</div>
        <Card title="View your installments">
          <Form label="Sign in" fields={[['cnic', 'CNIC (e.g. 42101-1234567-1)'], ['pin', '6-digit PIN', 'password']]}
            submit={async (body) => {
              const r = await api('/portal/login', { method: 'POST', body, auth: '' })
              sessionStorage.setItem(KEY, r.token); setAuth(r.token)
            }} />
          <p className="muted">The shop will give you your PIN.</p>
        </Card>
      </div>
    )
  }
  if (changePin) {
    return (
      <div className="portal">
        <div className="row between"><div className="logo big"><i>Q</i> QistPro</div>
          <button className="btn ghost sm" onClick={() => { setChangePin(false); out() }}>{d ? 'Sign out' : 'Cancel'}</button></div>
        <Card title="Set your own PIN">
          <Form label="Save PIN" fields={[['current', 'Current PIN', 'password'], ['new', 'New 6-digit PIN', 'password'], ['again', 'New PIN again', 'password']]}
            submit={async ({ current, new: pin, again }) => {
              if (pin !== again) throw new Error('The two new PINs do not match')
              const r = await api('/portal/pin', { method: 'POST', body: { current, new: pin }, auth })
              sessionStorage.setItem(KEY, r.token); setChangePin(false); setAuth(r.token); toast('PIN changed')
            }} />
          <p className="muted">Only you should know this PIN.</p>
        </Card>
      </div>
    )
  }
  if (!d) return <Loading />
  const post = async (url, body, msg) => { await api(url, { method: 'POST', body, auth }); toast(msg); load() }
  const active = d.contracts.filter((c) => c.status === 'active')
  const pick = active.map((c) => [c.id, `${c.number} — ${c.item}`])
  return (
    <div className="portal">
      <div className="row between"><div><h1>{d.name}</h1><small>{d.company.name} · {d.company.phone}</small></div>
        <div className="row"><button className="btn ghost sm" onClick={() => setChangePin(true)}>Change PIN</button>
          <button className="btn ghost sm" onClick={out}>Sign out</button></div></div>
      {d.contracts.map((c) => (
        <Card key={c.id} title={`${c.item} · ${c.number}`} extra={<Badge v={c.status} />}>
          <div className="summary"><span>Total<b>{rs(c.total)}</b></span><span>Outstanding<b>{rs(c.outstanding)}</b></span></div>
          {c.installments.filter((i) => i.balance > 0).slice(0, 6).map((i) => (
            <div key={i.id} className="line"><span>Installment {i.seq} · {fmtDate(i.due_date)}{i.late_fee > 0 && ` · late fee ${rs(i.late_fee)}`}</span><b>{rs(i.balance)}</b></div>
          ))}
          <details><summary>Receipts ({c.receipts.length})</summary>
            {c.receipts.map((p) => <div key={p.id} className="line"><span>{p.receipt_no} · {fmtDate(p.paid_on)} · {p.method}</span><b>{rs(p.amount)}</b></div>)}
          </details>
        </Card>
      ))}
      {active.length > 0 && (
        <Card title="Online payment">
          <p className="pre">{d.pay_instructions || 'Please contact the shop for payment account details.'}</p>
          <Form key={'p' + d.claims.length} label="Submit payment" initial={{ method: 'easypaisa' }}
            fields={[['contract_id', 'Contract', 'select', pick], ['amount', 'Amount (Rs)', 'number'],
              ['method', 'Method', 'select', [['easypaisa', 'Easypaisa'], ['jazzcash', 'JazzCash'], ['bank', 'Bank / Raast']]], ['reference', 'Transaction ID']]}
            submit={(b) => post('/portal/claims', { ...b, contract_id: Number(b.contract_id) }, 'Submitted. A receipt will be issued after verification.')} />
          {d.claims.map((x) => <div key={x.id} className="line"><span>{x.contract_number} · {x.reference} <Badge v={x.status} /></span><b>{rs(x.amount)}</b></div>)}
        </Card>
      )}
      {active.length > 0 && (
        <Card title="Complaint">
          <Form key={'c' + d.complaints.length} label="Send complaint" fields={[['contract_id', 'Contract', 'select', pick], ['subject', 'Subject'], ['description', 'Details', 'textarea', null, { required: false }]]}
            submit={(b) => post('/portal/complaints', { ...b, contract_id: Number(b.contract_id) }, 'Your complaint has been registered')} />
          {d.complaints.map((x) => <div key={x.id} className="line"><span>{x.number} · {x.subject}</span><Badge v={x.status} /></div>)}
        </Card>
      )}
    </div>
  )
}
