import { useState } from 'react'
import { api, fmtDate, rs } from '../api'
import { Badge, Card, Form, Head, Loading, Modal, Stat, Table, useApp, useData } from '../ui'

const opt = { required: false }

export function Overview() {
  const [d] = useData('/platform/overview')
  if (!d) return <Loading />
  return (
    <>
      <Head title="Platform Overview" sub="Your SaaS business at a glance" />
      <div className="stats">
        <Stat label="Companies" value={d.total} hint="All registered" />
        <Stat label="Active" value={d.active} hint="Live subscriptions" tone="green" />
        <Stat label="Monthly revenue" value={rs(d.mrr)} hint="Active plan prices" tone="cyan" />
        <Stat label="Total collected" value={rs(d.collected)} hint="Subscription payments" />
      </div>
      <Card title="Expiring within 15 days">
        <Table rows={d.expiring} search={false} empty="No subscription is about to expire." columns={[
          ['Company', (r) => r.name], ['Plan', (r) => r.plan], ['Expires', (r) => fmtDate(r.expires_at)], ['Days left', (r) => r.days_left]]} />
      </Card>
      <Card title="Subscription payments">
        <Table rows={d.payments} columns={[
          ['Date', (r) => fmtDate(r.paid_on)], ['Company', (r) => r.tenant], ['Months', (r) => r.months],
          ['Amount', (r) => <b>{rs(r.amount)}</b>], ['Note', (r) => r.note || '—']]} />
      </Card>
    </>
  )
}

export function Companies() {
  const { toast } = useApp()
  const [rows, reload] = useData('/platform/tenants')
  const [plans] = useData('/platform/plans')
  const [modal, setModal] = useState(null)
  if (!plans) return <Loading />
  const planOpts = plans.filter((p) => p.active).map((p) => [p.id, `${p.name} — ${rs(p.price)}/month`])
  const done = (msg) => { toast(msg); setModal(null); reload() }
  return (
    <>
      <Head title="Companies" sub="Onboard, renew or suspend subscribers">
        <button className="btn" onClick={() => setModal({ type: 'new' })}>✚ Add company</button>
      </Head>
      <Card>
        <Table rows={rows} columns={[
          ['Company', (r) => <><b>{r.name}</b><small>{r.admin_email}</small></>], ['Plan', (r) => r.plan],
          ['Usage', (r) => <>{r.branches} branches<small>{r.users} users · {r.customers} customers</small></>],
          ['Expires', (r) => fmtDate(r.expires_at)], ['Status', (r) => <Badge v={r.state} />],
          ['', (r) => (
            <div className="row">
              <button className="btn sm" onClick={() => setModal({ type: 'renew', t: r })}>Renew</button>
              <button className="btn ghost sm" onClick={() => setModal({ type: 'edit', t: r })}>Edit</button>
            </div>)]]} />
      </Card>
      {modal?.type === 'new' && (
        <Modal wide title="New company" onClose={() => setModal(null)}>
          <Form label="Create company" initial={{ months: 1 }} fields={[
            ['name', 'Company name'], ['phone', 'Phone', 'tel', null, opt], ['address', 'Address', 'text', null, opt],
            ['plan_id', 'Plan', 'select', planOpts], ['months', 'Months paid', 'number'],
            ['admin_name', 'Admin name'], ['admin_email', 'Admin email', 'email'], ['admin_password', 'Admin password (min 8)', 'password']]}
            submit={async (body) => { await api('/platform/tenants', { method: 'POST', body }); done('Company created') }} />
        </Modal>
      )}
      {modal?.type === 'edit' && (
        <Modal title="Edit company" onClose={() => setModal(null)}>
          <Form initial={modal.t} fields={[
            ['name', 'Company name'], ['phone', 'Phone', 'tel', null, opt], ['address', 'Address', 'text', null, opt],
            ['plan_id', 'Plan', 'select', plans.map((p) => [p.id, p.name])],
            ['status', 'Status', 'select', [['active', 'Active'], ['suspended', 'Suspended']]]]}
            submit={async (body) => { await api('/platform/tenants/' + modal.t.id, { method: 'PUT', body }); done('Company updated') }} />
        </Modal>
      )}
      {modal?.type === 'renew' && (
        <Modal title={'Renew — ' + modal.t.name} onClose={() => setModal(null)}>
          <Form label="Renew subscription" initial={{ months: 1, amount: modal.t.price }} fields={[
            ['months', 'Months', 'number'], ['amount', 'Amount received (Rs)', 'number'], ['note', 'Note', 'text', null, opt]]}
            submit={async (body) => { await api(`/platform/tenants/${modal.t.id}/renew`, { method: 'POST', body }); done('Subscription renewed') }} />
        </Modal>
      )}
    </>
  )
}

export function Plans() {
  const { toast } = useApp()
  const [rows, reload] = useData('/platform/plans')
  const [edit, setEdit] = useState(null)
  if (!rows) return <Loading />
  return (
    <>
      <Head title="Plans" sub="Pricing and limits for subscribers">
        <button className="btn" onClick={() => setEdit({ active: true })}>✚ Add plan</button>
      </Head>
      <div className="stats">
        {rows.map((p) => (
          <button key={p.id} className="stat violet plan-card" onClick={() => setEdit(p)}>
            <span>{p.name}{!p.active && ' (inactive)'}</span><strong>{rs(p.price)}<em>/month</em></strong>
            <small>{p.max_branches} branches · {p.max_users} users · {p.max_customers.toLocaleString()} customers</small>
          </button>
        ))}
      </div>
      {edit && (
        <Modal title={edit.id ? 'Edit plan' : 'New plan'} onClose={() => setEdit(null)}>
          <Form initial={edit} fields={[['name', 'Plan name'], ['price', 'Monthly price (Rs)', 'number'],
            ['max_branches', 'Max branches', 'number'], ['max_users', 'Max users', 'number'],
            ['max_customers', 'Max customers', 'number'], ['active', 'Active', 'checkbox']]}
            submit={async (body) => {
              await api(edit.id ? '/platform/plans/' + edit.id : '/platform/plans', { method: edit.id ? 'PUT' : 'POST', body })
              toast('Plan saved'); setEdit(null); reload()
            }} />
        </Modal>
      )}
    </>
  )
}
