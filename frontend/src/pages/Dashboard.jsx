import { useNavigate } from 'react-router-dom'
import { fmtDate, rs } from '../api'
import { Badge, Card, Head, Loading, Stat, Table, useApp, useData } from '../ui'

function Trend({ data }) {
  const max = Math.max(1, ...data.flatMap((d) => [d.due, d.collected]))
  return (
    <>
      <div className="chart">
        {data.map((d) => (
          <div key={d.month} className="group">
            <div className="bars">
              <i className="due" style={{ height: `${(d.due / max) * 100}%` }} title={`Due ${rs(d.due)}`} />
              <i className="got" style={{ height: `${(d.collected / max) * 100}%` }} title={`Collected ${rs(d.collected)}`} />
            </div>
            <span>{d.month}</span>
          </div>
        ))}
      </div>
      <div className="legend"><span className="due">Installments due</span><span className="got">Collected</span></div>
    </>
  )
}

function Ring({ value }) {
  return (
    <div className="ring" style={{ '--p': Math.min(value, 100) }}>
      <div><strong>{value}%</strong><small>of this month's dues recovered</small></div>
    </div>
  )
}

export default function Dashboard() {
  const { bq, user } = useApp()
  const go = useNavigate()
  const [d] = useData('/dashboard?' + bq)
  if (!d) return <Loading />
  const maxAge = Math.max(1, ...Object.values(d.ageing))
  return (
    <>
      <Head title={`Welcome, ${user.name.split(' ')[0]}`} sub="Live view of collections and recovery">
        <button className="btn" onClick={() => go('/sales/new')}>✚ New sale</button>
      </Head>
      <div className="stats">
        <Stat label="Collected today" value={rs(d.today_collection)} hint="All payment methods" tone="cyan" />
        <Stat label="Collected this month" value={rs(d.month_collection)} hint="Including down payments" tone="green" />
        <Stat label="Outstanding" value={rs(d.outstanding)} hint={`${d.active_contracts} active contracts`} />
        <Stat label="Overdue" value={rs(d.overdue)} hint={`${d.overdue_count} installments late`} tone="red" />
      </div>
      <div className="stats">
        <Stat label="Stock value" value={rs(d.stock_value)} hint="At cost price" tone="cyan" />
        <Stat label="Low / out of stock" value={d.low_stock} hint="Products to reorder" tone="red" />
        <Stat label="Open complaints" value={d.open_complaints} hint="Open or in progress" />
        <Stat label="Returns waiting" value={d.pending_returns} hint="Need admin decision" tone="green" />
      </div>
      <div className="grid two-one">
        <Card title="Due vs collected — last 6 months"><Trend data={d.trend} /></Card>
        <Card title="Recovery rate"><Ring value={d.recovery_rate} /></Card>
      </div>
      <div className="grid two-one">
        <Card title="Due in next 7 days">
          <Table rows={d.upcoming} search={false} onRow={(r) => go('/contracts/' + r.contract_id)}
            empty="No installments due this week." columns={[
              ['Customer', (r) => r.customer], ['Item', (r) => r.item], ['Due', (r) => fmtDate(r.due_date)],
              ['Amount', (r) => rs(r.balance)], ['Status', (r) => <Badge v={r.status} />]]} />
        </Card>
        <Card title="Overdue ageing">
          {Object.entries(d.ageing).map(([k, v]) => (
            <div key={k} className="meter">
              <div><span>{k}</span><b>{rs(v)}</b></div>
              <i><em style={{ width: `${(v / maxAge) * 100}%` }} /></i>
            </div>
          ))}
        </Card>
      </div>
      <Card title="Recent receipts">
        <Table rows={d.recent} search={false} columns={[
          ['Receipt', (r) => r.receipt_no], ['Customer', (r) => r.customer], ['Date', (r) => fmtDate(r.paid_on)],
          ['Method', (r) => r.method], ['Amount', (r) => <b>{rs(r.amount)}</b>]]} />
      </Card>
    </>
  )
}
