import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, fmtDate, rs } from '../api'
import { Badge, Card, Form, Head, Loading, Modal, Stat, Table, useApp, useData } from '../ui'
import { Documents } from './Docs'
import { customerFields } from './Sales'

export default function CustomerProfile() {
  const { id } = useParams()
  const { branches, toast } = useApp()
  const [p, reload] = useData(`/customers/${id}/profile`)
  const [edit, setEdit] = useState(false)
  const go = useNavigate()
  if (!p) return <Loading />
  const c = p.customer
  const info = [['Father', c.father_name], ['CNIC', c.cnic], ['Mobile', c.phone], ['Address', c.address],
    ['Branch', c.branch], ['Recovery officer', p.officer], ['Customer since', fmtDate(c.created_at)]]
  const guarantor = [['Name', c.guarantor_name], ['CNIC', c.guarantor_cnic], ['Phone', c.guarantor_phone],
    ['Address', c.guarantor_address]]
  const list = (items) => <div className="info">{items.map(([k, v]) => <span key={k}>{k}<b>{v || '—'}</b></span>)}</div>
  const save = async (body) => {
    await api('/customers/' + c.id, { method: 'PUT', body })
    toast('Customer saved'); setEdit(false); reload()
  }

  return (
    <>
      <Head title={c.name} sub={`${c.cnic} · ${c.phone} · ${c.branch}`}>
        {p.blacklisted && <Badge v="blacklisted" />}
        {p.days > 0 && <Badge v="overdue" />}
        <button className="btn" onClick={() => setEdit(true)}>✎ Edit</button>
        <button className="btn ghost" onClick={() => go('/customers')}>All customers</button>
      </Head>
      {p.blacklisted && <Card><p><b>Blacklisted:</b> {p.blacklist_reason || 'No reason recorded'}</p></Card>}
      <div className="stats">
        <Stat label="Purchases" value={rs(p.totals.sales)} hint="Active and completed sales" />
        <Stat label="Paid" value={rs(p.totals.paid)} hint={`${p.payments.length} receipts`} tone="green" />
        <Stat label="Outstanding" value={rs(p.totals.outstanding)} hint="Including late fees" tone="cyan" />
        <Stat label="Overdue" value={rs(p.totals.overdue)} hint={p.days ? `${p.days} days late` : 'Nothing late'} tone="red" />
      </div>
      <Card title="Personal details">{list(info)}</Card>
      <Card title="Guarantor">{list(guarantor)}</Card>
      <Card title="Contracts">
        <Table rows={p.contracts} search={false} onRow={(r) => go('/contracts/' + r.id)} columns={[
          ['Contract', (r) => <b>{r.number}</b>], ['Item', (r) => <>{r.item}<small>{r.serial_no}</small></>],
          ['Sale date', (r) => fmtDate(r.sale_date)], ['Total', (r) => rs(r.total_price)],
          ['Outstanding', (r) => rs(r.outstanding)], ['Overdue', (r) => (r.overdue ? rs(r.overdue) : '—')],
          ['Status', (r) => <Badge v={r.status} />]]} />
      </Card>
      <Card title="Payments">
        <Table rows={p.payments} search={false} columns={[
          ['Receipt', (r) => r.receipt_no], ['Date', (r) => fmtDate(r.paid_on)], ['Contract', (r) => r.contract_number],
          ['Method', (r) => r.method], ['Amount', (r) => (r.voided ? <s>{rs(r.amount)}</s> : <b>{rs(r.amount)}</b>)]]} />
      </Card>
      <Documents customerId={c.id} />
      <Card title="Follow-up history">
        <Table rows={p.visits} search={false} size={6} empty="No follow-ups yet." columns={[
          ['Date', (r) => fmtDate(r.at)], ['Type', (r) => r.kind], ['Result', (r) => <Badge v={r.outcome} />],
          ['Note', (r) => r.note], ['Promise', (r) => (r.promise_date ? fmtDate(r.promise_date) : '—')], ['By', (r) => r.by]]} />
      </Card>
      <Card title="Complaints">
        <Table rows={p.complaints} search={false} size={6} empty="No complaints." columns={[
          ['No.', (r) => r.number], ['Date', (r) => fmtDate(r.created_at)], ['Subject', (r) => r.subject],
          ['Status', (r) => <Badge v={r.status} />]]} />
      </Card>
      <Card title="Returns">
        <Table rows={p.returns} search={false} size={6} empty="No returns." columns={[
          ['No.', (r) => r.number], ['Contract', (r) => r.contract_number], ['Date', (r) => fmtDate(r.requested_on)],
          ['Reason', (r) => r.reason], ['Status', (r) => <Badge v={r.status} />]]} />
      </Card>
      {edit && (
        <Modal wide title="Edit customer" onClose={() => setEdit(false)}>
          <Form initial={c} submit={save} fields={customerFields(branches)} />
        </Modal>
      )}
    </>
  )
}
