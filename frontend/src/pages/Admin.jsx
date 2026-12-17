import { useState } from 'react'
import { api } from '../api'
import { Badge, Card, Form, Head, Loading, Modal, Table, useApp, useData } from '../ui'

const opt = { required: false }
const state = (r) => <Badge v={r.active ? 'active' : 'inactive'} />

export function Branches() {
  const { toast, reloadBranches, user } = useApp()
  const [rows, reload] = useData('/branches')
  const [edit, setEdit] = useState(null)
  return (
    <>
      <Head title="Branches" sub={`Your plan allows ${user.tenant.plan.max_branches} branch(es)`}>
        <button className="btn" onClick={() => setEdit({ active: true })}>✚ Add branch</button>
      </Head>
      <Card>
        <Table rows={rows} onRow={setEdit} columns={[
          ['Code', (r) => <b>{r.code}</b>], ['Name', (r) => r.name], ['City', (r) => r.city || '—'],
          ['Phone', (r) => r.phone || '—'], ['Status', state]]} />
      </Card>
      {edit && (
        <Modal title={edit.id ? 'Edit branch' : 'New branch'} onClose={() => setEdit(null)}>
          <Form initial={edit} fields={[['name', 'Branch name'], ['code', 'Short code'], ['city', 'City', 'text', null, opt],
            ['phone', 'Phone', 'tel', null, opt], ['active', 'Active', 'checkbox']]}
            submit={async (body) => {
              await api(edit.id ? '/branches/' + edit.id : '/branches', { method: edit.id ? 'PUT' : 'POST', body })
              toast('Branch saved'); setEdit(null); reload(); reloadBranches()
            }} />
        </Modal>
      )}
    </>
  )
}

export function Users() {
  const { toast, branches, user } = useApp()
  const [rows, reload] = useData('/users')
  const [edit, setEdit] = useState(null)
  return (
    <>
      <Head title="Users & Roles" sub={`Your plan allows ${user.tenant.plan.max_users} users`}>
        <button className="btn" onClick={() => setEdit({ active: true, role: 'accountant', branch_id: '' })}>✚ Add user</button>
      </Head>
      <Card>
        <Table rows={rows} onRow={(r) => setEdit({ ...r, branch_id: r.branch_id ?? '' })} columns={[
          ['Name', (r) => <b>{r.name}</b>], ['Email', (r) => r.email], ['Role', (r) => <Badge v={r.role} />],
          ['Branch', (r) => r.branch_name || 'All branches'], ['Status', state]]} />
      </Card>
      <Card title="Role permissions">
        <div className="info">
          <span>Admin<b>Everything: branches, users, settings, reschedule, cancel, void, waive</b></span>
          <span>Accountant<b>Customers, sales, payments, reminders, expenses, reports (own branch if assigned)</b></span>
          <span>Recovery officer<b>Phone screen only: assigned customers, cash collection, visit notes</b></span>
        </div>
      </Card>
      {edit && (
        <Modal title={edit.id ? 'Edit user' : 'New user'} onClose={() => setEdit(null)}>
          <Form initial={edit} fields={[['name', 'Name'], ['email', 'Email', 'email'],
            ['role', 'Role', 'select', [['accountant', 'Accountant'], ['recovery', 'Recovery officer'], ['admin', 'Admin']]],
            ['branch_id', 'Branch (accountant / officer)', 'select', [['', 'All branches'], ...branches.map((b) => [b.id, b.name])], opt],
            ['password', edit.id ? 'New password (optional)' : 'Password (min 8)', 'password', null, edit.id ? opt : {}],
            ['active', 'Active', 'checkbox']]}
            submit={async (body) => {
              body.branch_id = body.branch_id ? Number(body.branch_id) : null
              await api(edit.id ? '/users/' + edit.id : '/users', { method: edit.id ? 'PUT' : 'POST', body })
              toast('User saved'); setEdit(null); reload()
            }} />
        </Modal>
      )}
    </>
  )
}

function Options() {
  const { toast } = useApp()
  const [o] = useData('/options')
  if (!o) return <Loading />
  return (
    <Card title="Online payment">
      <Form initial={o} fields={[['pay_instructions', 'Payment accounts shown in the customer portal', 'textarea', null, opt]]}
        submit={async (body) => { await api('/options', { method: 'PUT', body }); toast('Saved') }} />
    </Card>
  )
}

export function Settings() {
  const { toast } = useApp()
  const [s] = useData('/settings')
  if (!s) return <Loading />
  const ready = Object.entries(s.gateway_ready)
  return (
    <>
      <Head title="Settings" sub="Company profile and reminder automation. Money rules are in Charges & Due Dates." />
      <Options />
      <Card title="Gateway status">
        <div className="row">{ready.map(([k, v]) => <span key={k} className="chip">{k}: {v ? 'connected' : 'not configured (manual)'}</span>)}</div>
        <p className="muted">API keys are set on the server in backend/.env</p>
      </Card>
      <Card>
        <Form initial={s} fields={[
          ['name', 'Company name'], ['phone', 'Phone', 'tel', null, opt], ['address', 'Address', 'text', null, opt],
          ['auto_reminders', 'Automatic reminders on', 'checkbox'],
          ['reminder_channel', 'Reminder channel', 'select', [['whatsapp', 'WhatsApp'], ['sms', 'SMS']]],
          ['remind_before_days', 'Remind days before due', 'number'], ['overdue_repeat_days', 'Repeat overdue every (days)', 'number'],
          ['tpl_upcoming', 'Message: before due', 'textarea'], ['tpl_due', 'Message: due today', 'textarea'],
          ['tpl_overdue', 'Message: overdue', 'textarea']]}
          submit={async (body) => { await api('/settings', { method: 'PUT', body }); toast('Settings saved') }}>
          <p className="full muted">Placeholders: {'{name} {amount} {item} {due_date} {company}'}</p>
        </Form>
      </Card>
    </>
  )
}

export function Audit() {
  const [rows] = useData('/audit')
  return (
    <>
      <Head title="Audit Log" sub="Who did what, and when" />
      <Card>
        <Table rows={rows} size={20} columns={[
          ['Time', (r) => r.at.slice(0, 16).replace('T', ' ')], ['User', (r) => r.user_name],
          ['Action', (r) => <b>{r.action}</b>], ['Detail', (r) => r.detail]]} />
      </Card>
    </>
  )
}
