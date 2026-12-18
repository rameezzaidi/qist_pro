import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, fmtDate, rs } from '../api'
import { Badge, Card, Form, Head, Loading, Modal, Select2, Stat, Table, useApp, useData } from '../ui'

const opt = { required: false }
const METHODS = ['cash', 'bank', 'easypaisa', 'jazzcash', 'cheque'].map((m) => [m, m])

export function Closing() {
  const { user, branches, branch, toast, ask, bq } = useApp()
  const [picked, setPicked] = useState('')
  const id = user.branch_id || picked || branch || branches[0]?.id
  const [rows, reload] = useData('/closings?' + bq)
  if (!id) return <Loading />
  return (
    <>
      <Head title="Daily Cash Closing" sub="Count the drawer, record the difference and lock the day">
        {!user.branch_id && (
          <Select2 label="Branch to close" value={id} onChange={setPicked} options={branches.map((b) => [b.id, b.name])} />)}
      </Head>
      <Today key={id} branchId={Number(id)} onClosed={reload} count={rows?.length} />
      <Card title="Closing history">
        <Table rows={rows} empty="No day has been closed yet." columns={[
          ['Date', (r) => <b>{fmtDate(r.day)}</b>], ['Branch', (r) => r.branch], ['Opening', (r) => rs(r.opening)],
          ['Cash in', (r) => rs(r.cash_in)], ['Cash out', (r) => rs(r.cash_out)], ['Counted', (r) => rs(r.counted)],
          ['Difference', (r) => (r.difference ? <b className="bad">{rs(r.difference)}</b> : 'OK')],
          ['Handed over', (r) => rs(r.handed_over)], ['By', (r) => <>{r.closed_by}<small>{r.note}</small></>],
          ['', (r) => user.role === 'admin' && <button className="btn ghost sm" onClick={async () => {
            if (!await ask('The closing for this day will be removed and the day opens again for entries.', { title: 'Reopen this day?', tone: 'danger', ok: 'Reopen' })) return
            try { await api('/closings/' + r.id, { method: 'DELETE' }); toast('Day reopened'); reload() } catch (e) { toast(e.message, 'err') }
          }}>Reopen</button>]]} />
      </Card>
    </>
  )
}

function Today({ branchId, onClosed, count }) {
  const { toast } = useApp()
  const [d, reload] = useData(`/closing/preview?branch_id=${branchId}&n=${count ?? 0}`)
  if (!d) return <Loading />
  return (
    <>
      <div className="stats">
        <Stat label="Opening cash" value={rs(d.opening)} hint="Left from last closing" />
        <Stat label="Cash received" value={rs(d.cash_in)} hint="Cash receipts" tone="green" />
        <Stat label="Cash paid out" value={rs(d.cash_out)} hint="Expenses, refunds, suppliers" tone="red" />
        <Stat label="Should be in drawer" value={rs(d.expected)} hint={d.closed ? 'Today is closed' : 'Before closing'} tone="cyan" />
      </div>
      {!d.closed && (
        <Card title="Close today">
          <Form label="Close the day" initial={{ opening: 0, counted: Math.max(d.expected, 0), handed_over: 0 }}
            fields={[...(d.first ? [['opening', 'Cash already in drawer this morning (Rs)', 'number']] : []), ['counted', 'Counted cash (Rs)', 'number'], ['handed_over', 'Handed over / deposited (Rs)', 'number'],
              ['note', 'Note (required if different)', 'text', null, opt]]}
            submit={async (b) => { await api('/closings', { method: 'POST', body: { ...b, branch_id: branchId } }); toast('Day closed'); reload(); onClosed() }} />
        </Card>
      )}
    </>
  )
}

export function Suppliers() {
  const { toast, branches, branch, user } = useApp()
  const [rows, reload] = useData('/suppliers')
  const [modal, setModal] = useState(null)
  const here = user.branch_id || Number(branch) || branches[0]?.id
  const done = (msg) => { toast(msg); setModal(null); reload() }
  return (
    <>
      <Head title="Supplier Ledger" sub={`Total payable: ${rs(rows?.reduce((s, r) => s + r.payable, 0))}`}>
        <button className="btn" onClick={() => setModal({ type: 'new' })}>✚ Add supplier</button>
      </Head>
      <Card>
        <Table rows={rows} empty="No suppliers yet." columns={[
          ['Supplier', (r) => <><b>{r.name}</b><small>{r.phone}</small></>], ['Purchased', (r) => rs(r.purchased)],
          ['Paid', (r) => rs(r.paid)], ['Payable', (r) => <b className={r.payable > 0 ? 'bad' : ''}>{rs(r.payable)}</b>],
          ['', (r) => (
            <div className="row">
              <button className="btn sm" onClick={() => setModal({ type: 'entry', s: r })}>Add entry</button>
              <button className="btn ghost sm" onClick={() => setModal({ type: 'ledger', s: r })}>Ledger</button>
            </div>)]]} />
      </Card>
      {modal?.type === 'new' && (
        <Modal title="New supplier" onClose={() => setModal(null)}>
          <Form fields={[['name', 'Name'], ['phone', 'Phone', 'tel', null, opt], ['address', 'Address', 'text', null, opt]]}
            submit={async (b) => { await api('/suppliers', { method: 'POST', body: b }); done('Supplier added') }} />
        </Modal>
      )}
      {modal?.type === 'entry' && (
        <Modal title={modal.s.name} onClose={() => setModal(null)}>
          <Form initial={{ branch_id: here, kind: 'payment' }} fields={[
            ['kind', 'Type', 'select', [['payment', 'Payment to supplier'], ['purchase', 'Purchase on credit']]],
            ['branch_id', 'Branch', 'select', branches.map((b) => [b.id, b.name])], ['amount', 'Amount (Rs)', 'number'],
            ['method', 'Payment method', 'select', METHODS], ['note', 'Note', 'text', null, opt]]}
            submit={async (b) => { await api(`/suppliers/${modal.s.id}/entries`, { method: 'POST', body: { ...b, branch_id: Number(b.branch_id) } }); done('Entry saved') }} />
        </Modal>
      )}
      {modal?.type === 'ledger' && <Ledger s={modal.s} onClose={() => setModal(null)} />}
    </>
  )
}

function Ledger({ s, onClose }) {
  const [rows] = useData(`/suppliers/${s.id}/ledger`)
  return (
    <Modal wide title={'Ledger — ' + s.name} onClose={onClose}>
      <Table rows={rows} columns={[['Date', (r) => fmtDate(r.day)], ['Type', (r) => <Badge v={r.kind} />],
        ['Note', (r) => <>{r.note || '—'}<small>{r.method} {r.branch}</small></>], ['Amount', (r) => rs(r.amount)], ['Balance', (r) => <b>{rs(r.balance)}</b>]]} />
    </Modal>
  )
}

export function Claims() {
  const { bq, toast, ask } = useApp()
  const [status, setStatus] = useState('pending')
  const [rows, reload] = useData(`/claims?status=${status}&${bq}`)
  const decide = async (r, approve) => {
    if (!await ask(approve ? `Check that ${rs(r.amount)} has reached your account (ref ${r.reference}). A receipt will be created.` : 'The customer will be told the payment was not accepted.', { title: approve ? 'Money received?' : 'Reject this payment?', tone: approve ? 'ok' : 'danger', ok: approve ? 'Yes, received' : 'Reject' })) return
    try { await api(`/claims/${r.id}/decide`, { method: 'POST', body: { approve } }); toast(approve ? 'Receipt created' : 'Rejected') }
    catch (e) { toast(e.message, 'err') }
    reload()
  }
  return (
    <>
      <Head title="Online Payments" sub="Sent by customers from the portal. Verify in your bank or wallet first.">
        <div className="tabs">{['pending', 'verified', 'rejected'].map((s) => <button key={s} className={status === s ? 'on' : ''} onClick={() => setStatus(s)}>{s}</button>)}</div>
      </Head>
      <Card>
        <Table rows={rows} empty={`No ${status} payments.`} columns={[
          ['Date', (r) => fmtDate(r.at)], ['Customer', (r) => <>{r.customer}<small>{r.contract_number}</small></>],
          ['Method', (r) => r.method], ['Transaction ID', (r) => <b>{r.reference}</b>], ['Amount', (r) => <b>{rs(r.amount)}</b>],
          ['Outstanding', (r) => rs(r.outstanding)], ['Status', (r) => <><Badge v={r.status} /><small>{r.decided_by}</small></>],
          ['', (r) => r.status === 'pending' && (
            <div className="row">
              <button className="btn sm" onClick={() => decide(r, true)}>Verify</button>
              <button className="btn ghost sm danger" onClick={() => decide(r, false)}>Reject</button>
            </div>)]]} />
      </Card>
    </>
  )
}

export function Approvals() {
  const { bq, user } = useApp()
  const go = useNavigate()
  const [rows] = useData('/contracts?status=pending&' + bq)
  return (
    <>
      <Head title="Sale Approvals" sub={user.role === 'admin' ? 'Open a sale to approve or reject it' : 'Waiting for the admin'} />
      <Card>
        <Table rows={rows} onRow={(r) => go('/contracts/' + r.id)} empty="Nothing is waiting for approval." columns={[
          ['Contract', (r) => <b>{r.number}</b>], ['Customer', (r) => r.customer], ['Item', (r) => r.item], ['Branch', (r) => r.branch],
          ['Total', (r) => rs(r.total_price)], ['Financed', (r) => <b>{rs(r.total_price - r.down_payment)}</b>], ['Date', (r) => fmtDate(r.sale_date)]]} />
      </Card>
    </>
  )
}
