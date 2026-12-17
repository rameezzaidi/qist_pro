import { useState } from 'react'
import { downloadCsv, iso, rs } from '../api'
import { Card, Head, Loading, Stat, Table, useApp, useData } from '../ui'

const columns = (label) => [[label, (r) => <b>{r.name}</b>], ['Units', (r) => r.units], ['Sales', (r) => rs(r.sales)],
  ['Cost', (r) => rs(r.cost)], ['Profit', (r) => <b className={r.profit < 0 ? 'bad' : 'good'}>{rs(r.profit)}</b>],
  ['Margin', (r) => (r.sales ? Math.round((r.profit / r.sales) * 100) + '%' : '—')]]

export default function Profit() {
  const { bq } = useApp()
  const [from, setFrom] = useState(() => iso().slice(0, 8) + '01')
  const [to, setTo] = useState(() => iso())
  const [d] = useData(`/profit?date_from=${from}&date_to=${to}&${bq}`)
  const lines = d && [['Gross profit on sales', d.sales.profit], ['Late fees received', d.late_fees], ['Kept from returned sales', d.kept_from_returns],
    ['Damaged returns (cost lost)', -d.damaged_returns], ['Stock damage / shortage', -d.stock_loss], ...d.expense_lines.map((e) => ['Expense: ' + e.name, -e.amount])]
  return (
    <>
      <Head title="Profit & Loss" sub="Profit of a sale is counted on its sale date, even though the money comes in installments">
        <input type="date" aria-label="From" value={from} onChange={(e) => e.target.value && setFrom(e.target.value)} />
        <input type="date" aria-label="To" value={to} onChange={(e) => e.target.value && setTo(e.target.value)} />
        {d && <button className="btn ghost" onClick={() => downloadCsv('profit', [...d.by_product])}>Export CSV</button>}
      </Head>
      {!d ? <Loading /> : (
        <>
          <div className="stats">
            <Stat label="Sales" value={rs(d.sales.sales)} hint={d.sales.units + ' items'} />
            <Stat label="Cost of goods" value={rs(d.sales.cost)} hint="Purchase price" tone="cyan" />
            <Stat label="Expenses" value={rs(d.expenses)} hint="This period" tone="red" />
            <Stat label="Net profit" value={rs(d.net)} hint={d.net < 0 ? 'Loss' : 'After all items below'} tone={d.net < 0 ? 'red' : 'green'} />
          </div>
          {d.unknown_cost.count > 0 && <div className="alert">⚠ {d.unknown_cost.count} sales ({rs(d.unknown_cost.sales)}) are not counted: the item was typed by hand, so its cost is unknown. Choose products from stock to include them.</div>}
          <Card title="Statement">
            {lines.map(([name, amount]) => <div key={name} className="line"><span>{name}</span><b className={amount < 0 ? 'bad' : ''}>{rs(amount)}</b></div>)}
            <div className="line"><b>Net profit</b><b className={d.net < 0 ? 'bad' : 'good'}>{rs(d.net)}</b></div>
          </Card>
          <Card title="By month"><Table search={false} rows={d.by_month} columns={columns('Month')} /></Card>
          <Card title="By branch"><Table search={false} rows={d.by_branch} columns={columns('Branch')} /></Card>
          <Card title="By product"><Table rows={d.by_product} columns={columns('Product')} /></Card>
        </>
      )}
    </>
  )
}
