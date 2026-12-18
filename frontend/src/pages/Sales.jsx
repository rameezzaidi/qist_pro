import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, fmtDate, iso, rs } from '../api'
import { Badge, Card, Form, Head, Loading, Modal, Select2, Stat, Table, useApp, useData } from '../ui'
import Receipt from './Receipt'
import { ComplaintForm, ReturnForm } from './Service'
import { Agreement, Documents } from './Docs'

const FREQ = [['monthly', 'Monthly'], ['fortnightly', 'Every 2 weeks'], ['weekly', 'Weekly']]
const opt = { required: false }
const nextMonth = () => { const d = new Date(); d.setDate(Math.min(d.getDate(), 28)); d.setMonth(d.getMonth() + 1); return iso(d) }

export const customerFields = (branches) => [
  ['branch_id', 'Branch', 'select', branches.map((b) => [b.id, b.name])],
  ['name', 'Full name'], ['father_name', "Father's name", 'text', null, opt],
  ['cnic', 'CNIC'], ['phone', 'Mobile (03xx…)', 'tel'], ['address', 'Address', 'textarea', null, opt],
  ['guarantor_name', 'Guarantor name', 'text', null, opt], ['guarantor_cnic', 'Guarantor CNIC', 'text', null, opt],
  ['guarantor_phone', 'Guarantor phone', 'tel', null, opt],
  ['guarantor_address', 'Guarantor address', 'textarea', null, opt]]

export function Customers() {
  const { bq, branches, branch, toast } = useApp()
  const go = useNavigate()
  const [rows, reload] = useData('/customers?' + bq)
  const [edit, setEdit] = useState(null)
  const save = async (body) => {
    await api(edit.id ? '/customers/' + edit.id : '/customers', { method: edit.id ? 'PUT' : 'POST', body })
    toast('Customer saved'); setEdit(null); reload()
  }
  return (
    <>
      <Head title="Customers" sub="Buyer and guarantor records">
        <button className="btn" onClick={() => setEdit({ branch_id: branch || branches[0]?.id })}>✚ Add customer</button>
      </Head>
      <Card>
        <Table rows={rows} onRow={(r) => go('/customers/' + r.id)} columns={[
          ['Name', (r) => <><b>{r.name}</b><small>{r.father_name && 's/o ' + r.father_name}</small></>],
          ['CNIC', (r) => r.cnic], ['Phone', (r) => r.phone],
          ['Guarantor', (r) => <>{r.guarantor_name || '—'}<small>{r.guarantor_phone}</small></>],
          ['Branch', (r) => r.branch]]} />
      </Card>
      {edit && (
        <Modal wide title="New customer" onClose={() => setEdit(null)}>
          <Form initial={edit} submit={save} fields={customerFields(branches)} />
        </Modal>
      )}
    </>
  )
}

function ScheduleTable({ rows }) {
  return <Table rows={rows} search={false} size={12} columns={[
    ['#', (r) => r.seq], ['Due date', (r) => fmtDate(r.due_date)], ['Amount', (r) => rs(r.amount)]]} />
}

export function NewSale() {
  const { bq, toast, user } = useApp()
  const go = useNavigate()
  const [customers] = useData('/customers?' + bq)
  const [products] = useData('/products')
  const [branchStock, setBranchStock] = useState(null)
  const [values, setValues] = useState(null)
  const [plan, setPlan] = useState(null)
  const [options, setOptions] = useState(null)
  const [affordable, setAffordable] = useState('')
  const patch = useRef(() => {})

  // ready-made plans for this price and down payment
  useEffect(() => {
    const price = Number(values?.cash_price), down = Number(values?.down_payment || 0)
    if (!(price > 0) || down >= price) return setOptions(null)
    let live = true
    const timer = setTimeout(() => api('/schedule/options', { method: 'POST', body: { cash_price: price, down_payment: down, frequency: values.frequency || 'monthly' } })
      .then((o) => live && setOptions(o)).catch(() => live && setOptions(null)), 300)
    return () => { live = false; clearTimeout(timer) }
  }, [values?.cash_price, values?.down_payment, values?.frequency])

  useEffect(() => {
    if (!values || !(values.cash_price > 0) || !(values.count > 0) || !values.first_due) return setPlan(null)
    let live = true
    const timer = setTimeout(() => {
      const body = Object.fromEntries(['cash_price', 'markup_percent', 'down_payment', 'count'].map((k) => [k, Number(values[k] || 0)]))
      api('/schedule/preview', { method: 'POST', body: { ...body, frequency: values.frequency, first_due: values.first_due } })
        .then((p) => live && setPlan(p)).catch((e) => live && setPlan({ error: e.message }))
    }, 350)
    return () => { live = false; clearTimeout(timer) }
  }, [values])

  // stock shown in the picker belongs to the selected customer's branch
  const branchId = customers?.find((c) => c.id === Number(values?.customer_id))?.branch_id ?? customers?.[0]?.branch_id
  useEffect(() => {
    if (branchId) api('/products?branch_id=' + branchId).then(setBranchStock).catch((e) => toast(e.message, 'err'))
  }, [branchId, toast])

  const customerId = Number(values?.customer_id) || customers?.[0]?.id
  const [risk, setRisk] = useState(null)
  useEffect(() => {
    setRisk(null)
    if (customerId) api(`/customers/${customerId}/risk`).then(setRisk).catch(() => {})
  }, [customerId])

  const [serials] = useData('/units?status=in_stock')
  const [rules] = useData('/pricing')

  if (!customers || !products || !rules) return <Loading />
  const admin = user.role === 'admin'
  const rateLocked = !admin && !rules.staff_change_rate
  const dueLocked = !admin && !rules.staff_change_due
  const available = (serials || []).filter((u) => u.product_id === Number(values?.product_id) && u.branch_id === branchId)
  const sellable = (branchStock || []).filter((p) => p.active)
  return (
    <>
      <Head title="New installment sale" sub="The schedule is calculated while you type" />
      {!customers.length ? <Card><p>Add a customer first.</p><button className="btn" onClick={() => go('/customers')}>Go to customers</button></Card> : (
        <div className="grid two-one">
          <Card title="Sale details">
            {risk?.blocked && <div className="alert err">⛔ {risk.blocked}</div>}
            {risk?.warnings.map((w) => <div key={w} className="alert">⚠ {w}</div>)}
            <Form label="Create contract" onChange={setValues} bind={(fn) => { patch.current = fn }}
              derive={(name, val, current) => {
                if (name === 'count' || name === 'frequency') {
                  const count = Number(name === 'count' ? val : current.count), every = name === 'frequency' ? val : current.frequency
                  const next = { markup_percent: rules.percent[every][count] ?? current.markup_percent }
                  if (name === 'frequency') next.first_due = rules.first_due[every]
                  return next
                }
                if (name === 'customer_id') return { product_id: '', unit_id: '' }
                const p = name === 'product_id' && sellable.find((x) => x.id === Number(val))
                return p ? { cash_price: p.sale_price, item: p.name, unit_id: '' } : null
              }}
              initial={{ markup_percent: rules.percent.monthly[Math.min(12, rules.max_count)], down_payment: 0, count: Math.min(12, rules.max_count), first_due: rules.first_due.monthly }}
              fields={[
                ['customer_id', 'Customer', 'select', customers.map((c) => [c.id, `${c.name} — ${c.cnic}`])],
                ['product_id', 'Product from stock', 'select', [['', 'Other item (not in stock list)'], ...sellable.map((p) => [p.id, `${p.name} — ${p.stock} in stock`])], opt],
                ['unit_id', 'IMEI / serial from stock', 'select', [['', available.length ? 'Select…' : 'No serial registered'], ...available.map((u) => [u.id, u.serial])], opt],
                ['item', 'Item name'], ['serial_no', 'Or type serial no.', 'text', null, opt],
                ['cash_price', 'Cash price (Rs)', 'number'], ['down_payment', 'Down payment (Rs)', 'number'],
                ['markup_percent', rateLocked ? 'Markup / interest % (set by admin)' : 'Markup / interest % on financed amount', 'number', null, { step: '0.01', readOnly: rateLocked }],
                ['count', 'No. of installments', 'number'], ['frequency', 'Frequency', 'select', FREQ],
                ['first_due', dueLocked ? 'First due date (set by admin)' : 'First due date', 'date', null, { readOnly: dueLocked }]]}
              submit={async (body) => {
                const c = await api('/contracts', { method: 'POST', body: { ...body, product_id: Number(body.product_id) || null, unit_id: Number(body.unit_id) || null } })
                toast(c.status === 'pending' ? `${c.number} sent for admin approval` : `Contract ${c.number} created`); go('/contracts/' + c.id)
              }} />
          </Card>
          <div className="stack">
          <Card title="Quick plans">
            {!options ? <p className="muted">Enter the cash price to see ready-made plans.</p> : (() => {
              const want = Number(affordable)
              const best = want > 0 ? options.options.find((o) => o.installment <= want) : null
              const price = Number(values.cash_price)
              const pick = (o) => patch.current({ count: o.count, markup_percent: o.markup_percent })
              return (
                <>
                  <div className="chips"><span>Down payment</span>
                    {[0, 10, 20, 30, 50].map((pc) => {
                      const amount = Math.round((price * pc) / 100)
                      return <button key={pc} type="button" className={'chip' + (Number(values.down_payment || 0) === amount ? ' on' : '')}
                        disabled={amount < options.min_down} onClick={() => patch.current({ down_payment: amount })}>{pc ? pc + '%' : 'None'}</button>
                    })}
                  </div>
                  <label className="afford"><span>Customer can pay per installment (Rs)</span>
                    <input type="number" min="0" value={affordable} onChange={(e) => setAffordable(e.target.value)} placeholder="e.g. 5000" /></label>
                  {want > 0 && (best ? <div className="alert ok">✓ Best fit: {best.count} installments of {rs(best.installment)}.
                    <button type="button" className="btn sm" onClick={() => pick(best)}>Use this plan</button></div>
                    : <div className="alert">No plan is that low. The lowest is {rs(options.options.at(-1)?.installment)}.</div>)}
                  <div className="plans">
                    {options.options.map((o) => (
                      <button key={o.count} type="button" className={'plan' + (Number(values.count) === o.count ? ' on' : '') + (best?.count === o.count ? ' best' : '')} onClick={() => pick(o)}>
                        <b>{o.count} × {rs(o.installment)}</b>
                        <small>{o.markup_percent}% markup · total {rs(o.total)}</small>
                      </button>
                    ))}
                  </div>
                </>
              )
            })()}
          </Card>
          <Card title="Schedule preview">
            {!plan ? <p className="muted">Enter a price to see the installments.</p> : plan.error ? <p className="muted">{plan.error}</p> : (
              <>
                <div className="summary"><span>Total price<b>{rs(plan.total)}</b></span><span>Financed<b>{rs(plan.financed)}</b></span></div>
                <ScheduleTable rows={plan.rows} />
              </>
            )}
          </Card>
          </div>
        </div>
      )}
    </>
  )
}

export function Contracts() {
  const { bq } = useApp()
  const go = useNavigate()
  const [status, setStatus] = useState('')
  const [rows] = useData(`/contracts?status=${status}&${bq}`)
  return (
    <>
      <Head title="Contracts" sub="Every installment agreement">
        <Select2 label="Status" value={status} onChange={setStatus} options={[['', 'All statuses'], ['active', 'Active'], ['completed', 'Completed'],
          ['returned', 'Returned'], ['pending', 'Waiting approval'], ['rejected', 'Rejected'], ['cancelled', 'Cancelled']]} />
        <button className="btn" onClick={() => go('/sales/new')}>✚ New sale</button>
      </Head>
      <Card>
        <Table rows={rows} onRow={(r) => go('/contracts/' + r.id)} columns={[
          ['Contract', (r) => <b>{r.number}</b>], ['Customer', (r) => <>{r.customer}<small>{r.phone}</small></>],
          ['Item', (r) => r.item], ['Total', (r) => rs(r.total_price)], ['Outstanding', (r) => rs(r.outstanding)],
          ['Overdue', (r) => (r.overdue ? <b className="bad">{rs(r.overdue)}</b> : '—')],
          ['Next due', (r) => fmtDate(r.next_due)], ['Status', (r) => <Badge v={r.status} />]]} />
      </Card>
    </>
  )
}

function Settle({ id, onClose, onPaid }) {
  const [q] = useData(`/contracts/${id}/settlement`)
  return (
    <Modal title="Early settlement" onClose={onClose}>
      {!q ? <Loading /> : (
        <>
          <div className="summary"><span>Outstanding<b>{rs(q.outstanding)}</b></span><span>Discount<b>{rs(q.discount)}</b></span><span>Pay now<b>{rs(q.payable)}</b></span></div>
          <p className="muted">{q.percent}% of the markup in not-yet-due installments is given back. This receipt cannot be voided.</p>
          <Form label="Receive and close contract" fields={[['method', 'Method', 'select', ['cash', 'bank', 'easypaisa', 'jazzcash', 'card', 'cheque'].map((m) => [m, m])]]}
            submit={async (b) => onPaid(await api(`/contracts/${id}/settlement`, { method: 'POST', body: { ...b, amount: q.payable } }))} />
        </>
      )}
    </Modal>
  )
}


/** Shows where the money of a payment goes (before saving) or went (afterwards). */
function Allocation({ data }) {
  return (
    <div className="allocation">
      {data.lines.map((l) => (
        <div key={l.seq} className="line">
          <span>#{l.seq} · {fmtDate(l.due_date)} <Badge v={l.part} />{l.late_fee > 0 && ` late fee ${rs(l.late_fee)}`}</span>
          <b>{rs(l.principal + l.late_fee)}</b>
        </div>
      ))}
      {data.balance_after != null && <div className="line"><span>Balance after this payment</span><b>{rs(data.balance_after)}</b></div>}
    </div>
  )
}

function PayForm({ contract, amount, onSaved }) {
  const [v, setV] = useState({})
  const [plan, setPlan] = useState(null)
  const value = Number(v.amount) || 0
  useEffect(() => {
    let live = true
    setPlan(null)
    if (value <= 0) return
    const wait = setTimeout(() => api(`/contracts/${contract}/payments/preview`, { method: 'POST', body: { amount: value } })
      .then((d) => live && setPlan(d)).catch((e) => live && setPlan({ error: e.message })), 250)
    return () => { live = false; clearTimeout(wait) }
  }, [contract, value])
  return (
    <Form label="Save & print receipt" initial={{ amount }} onChange={setV}
      fields={[['amount', 'Amount (Rs)', 'number'],
        ['method', 'Method', 'select', ['cash', 'bank', 'easypaisa', 'jazzcash', 'card', 'cheque'].map((m) => [m, m])],
        ['note', 'Note', 'text', null, opt]]}
      submit={async (body) => onSaved(await api(`/contracts/${contract}/payments`, { method: 'POST', body }))}>
      {plan && <div className="full">{plan.error ? <div className="alert err">{plan.error}</div> : <Allocation data={plan} />}</div>}
    </Form>
  )
}

function PaymentDetail({ payment, onClose }) {
  const [d] = useData(`/payments/${payment.id}/allocation`)
  return (
    <Modal title={`Allocation of ${payment.receipt_no}`} onClose={onClose}>
      {!d ? <Loading /> : (
        <>
          {d.voided && <div className="alert err">Reversed: {d.void_reason}. The amounts below were taken back.</div>}
          {d.lines.length ? <Allocation data={d} /> : <p className="muted">Down payment: it is not split over installments.</p>}
        </>
      )}
    </Modal>
  )
}

export function ContractView() {
  const go = useNavigate()
  const { id } = useParams()
  const { user, toast, ask } = useApp()
  const [c, reload] = useData('/contracts/' + id)
  const [modal, setModal] = useState(null)
  const [receipt, setReceipt] = useState(null)
  if (!c) return <Loading />
  const admin = user.role === 'admin', active = c.status === 'active'
  const done = (msg) => { toast(msg); setModal(null); reload() }
  const post = (url, body) => api(url, { method: 'POST', body })
  const nxt = c.installments.find((i) => i.balance > 0)
  const info = c.customer_info
  const reason = [['reason', 'Reason', 'textarea']]
  const decide = async (approve) => {
    if (!await ask(approve ? 'This sale will become active and stock will be reduced.' : 'This sale will be rejected and the stock stays free.', { title: approve ? 'Approve this sale?' : 'Reject this sale?', tone: approve ? 'ok' : 'danger', ok: approve ? 'Approve' : 'Reject' })) return
    try { await post(`/contracts/${id}/decide`, { approve }); done(approve ? 'Sale approved' : 'Sale rejected') }
    catch (e) { toast(e.message, 'err') }
  }
  const pin = async () => {
    if (!await ask('Any old PIN stops working. The customer must set their own PIN at the next login.', { title: 'Create a new portal PIN?', ok: 'Create PIN' })) return
    try { setModal({ pin: await api(`/customers/${c.customer_id}/portal-pin`, { method: 'POST' }) }) }
    catch (e) { toast(e.message, 'err') }
  }

  return (
    <>
      <Head title={`${c.number} · ${c.customer}`} sub={`${c.item}${c.serial_no ? ' · ' + c.serial_no : ''} · ${c.branch}`}>
        <Badge v={c.status} />
        <button className="btn ghost" onClick={() => go('/customers/' + c.customer_id)}>☺ Customer profile</button>
        {active && <button className="btn" onClick={() => setModal('pay')}>₨ Receive payment</button>}
        {c.status === 'pending' && admin && <button className="btn" onClick={() => decide(true)}>✓ Approve sale</button>}
        {c.status === 'pending' && admin && <button className="btn ghost danger" onClick={() => decide(false)}>Reject</button>}
        {active && <button className="btn ghost" onClick={() => setModal('settle')}>Early settlement</button>}
        <button className="btn ghost" onClick={() => setModal('agreement')}>Agreement</button>
        <button className="btn ghost" onClick={pin}>Portal PIN</button>
        {(active || c.status === 'pending') && admin && <button className="btn ghost" onClick={() => setModal('charges')}>Change markup</button>}
        {active && admin && <button className="btn ghost" onClick={() => setModal('re')}>Reschedule</button>}
        {active && admin && <button className="btn ghost danger" onClick={() => setModal('cancel')}>Cancel</button>}
        {(active || c.status === 'completed') && <button className="btn ghost" onClick={() => setModal('return')}>↩ Return</button>}
        <button className="btn ghost" onClick={() => setModal('complaint')}>☏ Complaint</button>
        <button className="btn ghost" onClick={() => print()}>Print</button>
      </Head>
      <div className="stats">
        <Stat label="Total price" value={rs(c.total_price)} hint={`Down payment ${rs(c.down_payment)}`} />
        <Stat label="Received" value={rs(c.paid_total)} hint="All receipts" tone="green" />
        <Stat label="Outstanding" value={rs(c.outstanding)} hint="Including late fees" tone="cyan" />
        <Stat label="Overdue" value={rs(c.overdue)} hint={'Next due ' + fmtDate(c.next_due)} tone="red" />
      </div>
      <Card title="Customer & guarantor">
        <div className="info">
          <span>CNIC<b>{info.cnic}</b></span><span>Mobile<b>{info.phone}</b></span><span>Address<b>{info.address || '—'}</b></span>
          <span>Guarantor<b>{info.guarantor_name || '—'}</b></span><span>Guarantor CNIC<b>{info.guarantor_cnic || '—'}</b></span>
          <span>Guarantor phone<b>{info.guarantor_phone || '—'}</b></span>
        </div>
      </Card>
      <Documents customerId={c.customer_id} />
      <Card title="Installment schedule">
        <Table rows={c.installments} search={false} size={120} columns={[
          ['#', (r) => r.seq], ['Due date', (r) => fmtDate(r.due_date)], ['Amount', (r) => rs(r.amount)],
          ['Late fee', (r) => (r.late_fee ? rs(r.late_fee) : '—')], ['Paid', (r) => rs(r.paid + r.late_fee_paid)],
          ['Balance', (r) => <b>{rs(r.balance)}</b>], ['Status', (r) => <Badge v={r.status} />],
          ['', (r) => admin && (
            <div className="row">
              {active && r.balance > 0 && <button className="btn ghost sm" onClick={() => setModal({ due: r })}>Change date</button>}
              {r.late_fee > r.late_fee_paid && <button className="btn ghost sm" onClick={() => setModal({ waive: r.id })}>Waive fee</button>}
            </div>)]]} />
      </Card>
      <Card title="Payments">
        <Table rows={c.payments} search={false} size={50} columns={[
          ['Receipt', (r) => r.receipt_no], ['Date', (r) => fmtDate(r.paid_on)], ['Method', (r) => r.method],
          ['Amount', (r) => (r.voided ? <s>{rs(r.amount)}</s> : <b>{rs(r.amount)}</b>)],
          ['Received by', (r) => r.received_by_name],
          ['', (r) => (
            <div className="row">
              <button className="btn ghost sm" onClick={() => setReceipt(r)}>Receipt</button>
              <button className="btn ghost sm" onClick={() => setModal({ allocation: r })}>Allocation</button>
              {admin && !r.voided && r.kind === 'installment' &&
                <button className="btn ghost sm danger" onClick={() => setModal({ void: r.id })}>Void</button>}
              {r.voided && <Badge v="voided" />}
            </div>)]]} />
      </Card>

      {modal === 'pay' && (
        <Modal title="Receive payment" onClose={() => setModal(null)}>
          <p className="muted">Overdue installments are cleared first, then the current one; anything extra is an advance. Outstanding: {rs(c.outstanding)}</p>
          <PayForm contract={id} amount={nxt?.balance} onSaved={(p) => { done('Payment saved'); setReceipt(p) }} />
        </Modal>
      )}
      {modal?.allocation && <PaymentDetail payment={modal.allocation} onClose={() => setModal(null)} />}
      {modal === 'return' && (
        <Modal title="Return request" onClose={() => setModal(null)}>
          <ReturnForm contract={c} onDone={() => setModal(null)} />
        </Modal>
      )}
      {modal === 'complaint' && (
        <Modal wide title="New complaint" onClose={() => setModal(null)}>
          <ComplaintForm initial={{ customer_id: c.customer_id, contract_id: c.id }} onDone={() => setModal(null)} />
        </Modal>
      )}
      {modal === 'settle' && <Settle id={id} onClose={() => setModal(null)} onPaid={(p) => { done('Contract settled'); setReceipt(p) }} />}
      {modal === 'agreement' && <Agreement c={c} onClose={() => setModal(null)} />}
      {modal?.pin && (
        <Modal title="Customer portal PIN" onClose={() => setModal(null)}>
          <div className="amount center">{modal.pin.pin}</div>
          <p className="muted">Shown only once. Customer signs in at {modal.pin.link} with CNIC and this PIN.</p>
          <div className="form-foot"><a className="btn wa" href={modal.pin.wa_link} target="_blank" rel="noreferrer">Send on WhatsApp</a></div>
        </Modal>
      )}
      {modal === 're' && (
        <Modal title="Reschedule remaining amount" onClose={() => setModal(null)}>
          <p className="muted">Unpaid principal is split again. Paid history and charged late fees are kept.</p>
          <Form label="Reschedule" initial={{ count: 6, first_due: nextMonth() }}
            fields={[['count', 'New no. of installments', 'number'], ['frequency', 'Frequency', 'select', FREQ], ['first_due', 'First due date', 'date']]}
            submit={async (body) => { await post(`/contracts/${id}/reschedule`, body); done('Schedule updated') }} />
        </Modal>
      )}
      {modal === 'charges' && (
        <Modal title="Change markup / interest" onClose={() => setModal(null)}>
          <p className="muted">Total is recalculated on the financed amount and only unpaid installments change. Inform the customer and print the agreement again.</p>
          <Form label="Apply new markup" initial={{ markup_percent: c.markup_percent }}
            fields={[['markup_percent', 'Markup / interest % on financed amount', 'number', null, { step: '0.01' }], ...reason]}
            submit={async (body) => { await post(`/contracts/${id}/charges`, body); done('Markup updated') }} />
        </Modal>
      )}
      {modal?.due && (
        <Modal title={`Due date of installment #${modal.due.seq}`} onClose={() => setModal(null)}>
          <Form label="Change due date" initial={{ due_date: modal.due.due_date }}
            fields={[['due_date', 'New due date', 'date'], ['following', 'Also move all following installments', 'checkbox'],
              ['remove_late_fee', 'Remove unpaid late fee', 'checkbox'], ...reason]}
            submit={async (body) => { await post(`/contracts/${id}/due-dates`, { ...body, installment_id: modal.due.id }); done('Due date updated') }} />
        </Modal>
      )}
      {modal === 'cancel' && (
        <Modal title="Cancel contract" onClose={() => setModal(null)}>
          <Form label="Cancel contract" fields={reason}
            submit={async (body) => { await post(`/contracts/${id}/cancel`, body); done('Contract cancelled') }} />
        </Modal>
      )}
      {modal?.waive && (
        <Modal title="Waive late fee" onClose={() => setModal(null)}>
          <Form label="Waive" fields={reason}
            submit={async (body) => { await post(`/installments/${modal.waive}/waive`, body); done('Late fee waived') }} />
        </Modal>
      )}
      {modal?.void && (
        <Modal title="Void receipt" onClose={() => setModal(null)}>
          <Form label="Void receipt" fields={reason}
            submit={async (body) => { await post(`/payments/${modal.void}/void`, body); done('Receipt voided') }} />
        </Modal>
      )}
      {receipt && <Receipt p={receipt} onClose={() => setReceipt(null)} />}
    </>
  )
}
