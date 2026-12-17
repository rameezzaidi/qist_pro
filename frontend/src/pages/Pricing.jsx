import { api, fmtDate, rs } from '../api'
import { Card, Form, Head, Loading, Table, useApp, useData } from '../ui'

const opt = { required: false }

export default function Pricing() {
  const { toast } = useApp()
  const [p, reload] = useData('/pricing')
  if (!p) return <Loading />
  const example = [3, 6, 9, 12, 18, 24].filter((n) => n <= p.max_count).map((n) => {
    const percent = p.percent.monthly[n], total = 100000 + Math.round(80000 * percent / 100)
    return { id: n, n, percent, total, monthly: Math.floor((total - 20000) / n) }
  })
  return (
    <>
      <Head title="Charges & Due Dates" sub="Your selling rules. They apply to new sales; old contracts are changed from their own screen." />
        <Card title="Rules">
          <Form initial={p} submit={async (body) => { await api('/pricing', { method: 'PUT', body }); toast('Rules saved'); reload() }}
            fields={[
              ['charge_type', 'Markup / interest method', 'select', [['flat', 'One-time % on financed amount'], ['monthly', '% per month of the plan']]],
              ['rate', 'Rate %', 'number', null, { step: '0.01' }],
              ['plan_rates', 'Special rates, one per line: installments=rate (e.g. 6=12)', 'textarea', null, opt],
              ['min_down_percent', 'Minimum down payment % (staff)', 'number', null, { step: '0.01' }],
              ['max_count', 'Maximum installments (staff)', 'number'],
              ['due_day', 'Monthly due day, 1-28 (0 = same day as sale)', 'number'],
              ['grace_days', 'Grace days before late fee', 'number'],
              ['late_fee_type', 'Late fee type', 'select', [['fixed', 'Fixed amount (Rs)'], ['percent', 'Percent of installment'], ['none', 'No late fee']]],
              ['late_fee_value', 'Late fee value', 'number'],
              ['settle_discount', 'Early settlement: % of future markup given back', 'number'],
              ['approval_limit', 'Admin approval above financed Rs (0 = off)', 'number'],
              ['staff_change_rate', 'Staff may change markup on a sale', 'checkbox'],
              ['staff_change_due', 'Staff may change the first due date', 'checkbox']]} />
        </Card>
        <Card title="Example with saved rules">
          <p className="muted">Price {rs(100000)}, down payment {rs(20000)}, monthly. First due date: {fmtDate(p.first_due.monthly)}.</p>
          <Table rows={example} search={false} columns={[['Months', (r) => r.n], ['Charge', (r) => r.percent + '%'],
            ['Total', (r) => rs(r.total)], ['Per month', (r) => rs(r.monthly)]]} />
        </Card>
    </>
  )
}
