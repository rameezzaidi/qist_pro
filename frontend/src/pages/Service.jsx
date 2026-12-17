import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, fmtDate, rs } from '../api'
import { Badge, Card, Form, Head, Loading, Modal, Table, useApp, useData } from '../ui'

const opt = { required: false }
const CATEGORIES = ['product', 'warranty', 'service', 'payment', 'staff', 'other'].map((v) => [v, v[0].toUpperCase() + v.slice(1)])
const PRIORITY = [['high', 'High (1 day)'], ['medium', 'Medium (3 days)'], ['low', 'Low (7 days)']]
const STATUS = [['open', 'Open'], ['in_progress', 'In progress'], ['resolved', 'Resolved'], ['closed', 'Closed']]
const when = (d) => d.slice(0, 16).replace('T', ' ')

export function ReturnForm({ contract, onDone }) {
  const { toast, user } = useApp()
  return (
    <>
      <p className="muted">
        Received so far: {rs(contract.paid_total)} · Balance: {rs(contract.outstanding)}.{' '}
        {user.role === 'admin' ? 'Approve it from the Returns screen.' : 'An admin has to approve it.'}
      </p>
      <Form label="Submit return request" initial={{ refund_amount: 0 }}
        fields={[['condition', 'Item condition', 'select', [['resellable', 'Resellable (back to stock)'], ['damaged', 'Damaged (not restocked)']]],
          ['refund_amount', 'Refund to customer (Rs)', 'number'], ['reason', 'Reason for return', 'textarea']]}
        submit={async (body) => {
          await api('/returns', { method: 'POST', body: { ...body, contract_id: contract.id } })
          toast('Return request sent'); onDone()
        }} />
    </>
  )
}

export function Returns() {
  const { bq, user, toast } = useApp()
  const go = useNavigate()
  const [rows, reload] = useData('/returns?' + bq)
  const [contracts] = useData('/contracts?' + bq)
  const [modal, setModal] = useState(null)
  const [pick, setPick] = useState('')
  const returnable = contracts?.filter((c) => c.status === 'active' || c.status === 'completed') || []
  const chosen = returnable.find((c) => c.id === Number(pick))

  return (
    <>
      <Head title="Sale Returns" sub="Request, approve, restock and refund">
        <button className="btn" onClick={() => { setPick(''); setModal({ type: 'new' }) }}>✚ New return</button>
      </Head>
      <Card>
        <Table rows={rows} empty="No returns yet." columns={[
          ['Return', (r) => <><b>{r.number}</b><small>{fmtDate(r.requested_on)}</small></>],
          ['Customer', (r) => <>{r.customer}<small>{r.contract_number}</small></>],
          ['Item', (r) => <>{r.item}<small>{r.condition}</small></>],
          ['Reason', (r) => <div className="msg">{r.reason}{r.decision_note && <small>Admin: {r.decision_note}</small>}</div>],
          ['Received', (r) => rs(r.received)], ['Refund', (r) => <b>{rs(r.refund_amount)}</b>],
          [ 'Balance closed', (r) => rs(r.balance)], ['Status', (r) => <><Badge v={r.status} /><small>{r.decided_by}</small></>],
          ['', (r) => (
            <div className="row">
              <button className="btn ghost sm" onClick={() => go('/contracts/' + r.contract_id)}>Contract</button>
              {user.role === 'admin' && r.status === 'pending' && <button className="btn sm" onClick={() => setModal({ type: 'decide', row: r })}>Decide</button>}
            </div>)]]} />
      </Card>
      {modal?.type === 'new' && (
        <Modal title="New return" onClose={() => setModal(null)}>
          <label className="pick"><span>Contract</span>
            <select value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">Select a contract…</option>
              {returnable.map((c) => <option key={c.id} value={c.id}>{c.number} — {c.customer} — {c.item}</option>)}
            </select>
          </label>
          {chosen && <ReturnForm key={chosen.id} contract={chosen} onDone={() => { setModal(null); reload() }} />}
        </Modal>
      )}
      {modal?.type === 'decide' && (
        <Modal title={'Decide ' + modal.row.number} onClose={() => setModal(null)}>
          <p className="muted">Approving closes the contract: {rs(modal.row.balance)} balance is written off and {rs(modal.row.refund_amount)} is recorded as refunded.</p>
          <Form label="Confirm decision"
            fields={[['approve', 'Decision', 'select', [['yes', 'Approve return'], ['no', 'Reject']]], ['note', 'Note', 'text', null, opt]]}
            submit={async (b) => {
              await api(`/returns/${modal.row.id}/decide`, { method: 'POST', body: { approve: b.approve === 'yes', note: b.note } })
              toast('Decision saved'); setModal(null); reload()
            }} />
        </Modal>
      )}
    </>
  )
}

export function ComplaintForm({ initial = {}, onDone }) {
  const { bq, toast } = useApp()
  const [customers] = useData('/customers?' + bq)
  const [contracts] = useData('/contracts?' + bq)
  const [staff] = useData('/staff')
  const [customer, setCustomer] = useState(initial.customer_id)
  if (!customers || !contracts || !staff) return <Loading />
  if (!customers.length) return <p className="muted">Add a customer first.</p>
  const current = Number(customer || customers[0].id)
  const branchId = customers.find((c) => c.id === current)?.branch_id
  return (
    <Form label="Register complaint" initial={initial} onChange={(v) => setCustomer(v.customer_id)}
      derive={(name) => (name === 'customer_id' ? { contract_id: '', assigned_to: '' } : null)}
      fields={[['customer_id', 'Customer', 'select', customers.map((c) => [c.id, `${c.name} — ${c.phone}`])],
        ['contract_id', 'Related contract', 'select', [['', 'None'], ...contracts.filter((c) => c.customer_id === current).map((c) => [c.id, `${c.number} — ${c.item}`])], opt],
        ['category', 'Category', 'select', CATEGORIES], ['priority', 'Priority', 'select', PRIORITY],
        ['assigned_to', 'Assign to', 'select', [['', 'Not assigned'], ...staff.filter((s) => !s.branch_id || s.branch_id === branchId).map((s) => [s.id, s.name])], opt],
        ['subject', 'Subject'], ['description', 'Details', 'textarea', null, opt]]}
      submit={async (b) => {
        const x = await api('/complaints', { method: 'POST', body: { ...b, customer_id: Number(b.customer_id),
          contract_id: Number(b.contract_id) || null, assigned_to: Number(b.assigned_to) || null } })
        toast(`Complaint ${x.number} registered`); onDone()
      }} />
  )
}

function ComplaintView({ id, onClose, onSaved }) {
  const { toast } = useApp()
  const [x, reload] = useData('/complaints/' + id)
  const [staff] = useData('/staff')
  if (!x || !staff) return <Modal title="Complaint" onClose={onClose}><Loading /></Modal>
  return (
    <Modal wide title={`${x.number} · ${x.subject}`} onClose={onClose}>
      <div className="info">
        <span>Customer<b>{x.customer} ({x.phone})</b></span>
        <span>Contract<b>{x.contract_number ? `${x.contract_number} — ${x.item}` : '—'}</b></span>
        <span>Warranty till<b>{fmtDate(x.warranty_until)}</b></span>
        <span>Resolve by<b className={x.late ? 'bad' : ''}>{when(x.due_at)}{x.late && ' (late)'}</b></span>
      </div>
      {x.description && <p className="muted">{x.description}</p>}
      <ul className="timeline">
        {x.notes.map((n) => <li key={n.id}><b>{n.user_name}</b> <small>{when(n.at)}</small><div>{n.note}</div></li>)}
      </ul>
      <Form key={x.notes.length} label="Update complaint" initial={{ status: x.status, priority: x.priority, assigned_to: x.assigned_to ?? '' }}
        fields={[['status', 'Status', 'select', STATUS], ['priority', 'Priority', 'select', PRIORITY],
          ['assigned_to', 'Assigned to', 'select', [['', 'Not assigned'], ...staff.filter((s) => !s.branch_id || s.branch_id === x.branch_id).map((s) => [s.id, s.name])], opt],
          ['note', 'Note / resolution', 'textarea', null, opt]]}
        submit={async (b) => {
          await api('/complaints/' + id, { method: 'PUT', body: { ...b, assigned_to: Number(b.assigned_to) || null } })
          toast('Complaint updated'); reload(); onSaved()
        }} />
    </Modal>
  )
}

export function Complaints() {
  const { bq } = useApp()
  const [status, setStatus] = useState('')
  const [rows, reload] = useData(`/complaints?status=${status}&${bq}`)
  const [modal, setModal] = useState(null)
  return (
    <>
      <Head title="Complaints" sub="Track every complaint until it is resolved">
        <div className="tabs">
          {[['', 'All'], ...STATUS].map(([v, l]) => <button key={v} className={status === v ? 'on' : ''} onClick={() => setStatus(v)}>{l}</button>)}
        </div>
        <button className="btn" onClick={() => setModal('new')}>✚ New complaint</button>
      </Head>
      <Card>
        <Table rows={rows} onRow={(r) => setModal(r.id)} empty="No complaints." columns={[
          ['Complaint', (r) => <><b>{r.number}</b><small>{fmtDate(r.created_at)}</small></>],
          ['Customer', (r) => <>{r.customer}<small>{r.phone}</small></>],
          ['Subject', (r) => <>{r.subject}<small>{r.category}{r.item && ' · ' + r.item}</small></>],
          ['Priority', (r) => <Badge v={r.priority} />], ['Assigned', (r) => r.assignee || '—'],
          ['Resolve by', (r) => <span className={r.late ? 'bad' : ''}>{fmtDate(r.due_at)}{r.late && ' · late'}</span>],
          ['Status', (r) => <Badge v={r.status} />]]} />
      </Card>
      {modal === 'new' && <Modal wide title="New complaint" onClose={() => setModal(null)}><ComplaintForm onDone={() => { setModal(null); reload() }} /></Modal>}
      {typeof modal === 'number' && <ComplaintView id={modal} onClose={() => setModal(null)} onSaved={reload} />}
    </>
  )
}
