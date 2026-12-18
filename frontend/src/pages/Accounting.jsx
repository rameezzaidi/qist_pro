import { useState } from 'react'
import { downloadCsv, fmtDate, iso, rs } from '../api'
import { Badge, Card, Head, Loading, Select2, Stat, Table, useApp, useData } from '../ui'

const money = (n) => (n ? rs(n) : '—')
const signed = (n) => (n == null ? '—' : <b className={n < 0 ? 'bad' : ''}>{rs(Math.abs(n))} {n < 0 ? 'Cr' : 'Dr'}</b>)

function TrialBalance() {
  const { bq } = useApp()
  const [day, setDay] = useState(() => iso())
  const [d] = useData(`/accounting/trial-balance?as_of=${day}&${bq}`)
  if (!d) return <Loading />
  return (
    <Card title="Trial balance" extra={<div className="row">
      <input type="date" aria-label="As of" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} />
      <button className="btn ghost sm" onClick={() => downloadCsv('trial-balance', d.rows)}>Export CSV</button></div>}>
      {!d.balanced && <div className="alert err">Debit and credit do not match. Please run a backup restore test and contact support.</div>}
      <Table search={false} size={50} rows={d.rows.map((r) => ({ ...r, id: r.account }))} empty="No entries up to this date."
        columns={[['Code', (r) => r.account], ['Account', (r) => <b>{r.name}</b>], ['Type', (r) => r.type],
          ['Debit', (r) => money(r.debit)], ['Credit', (r) => money(r.credit)]]} />
      <div className="line"><b>Total {d.balanced && <Badge v="balanced" />}</b><b>Debit {rs(d.debit)} · Credit {rs(d.credit)}</b></div>
    </Card>
  )
}

function Journal() {
  const { bq } = useApp()
  const [from, setFrom] = useState(() => iso().slice(0, 8) + '01')
  const [to, setTo] = useState(() => iso())
  const [account, setAccount] = useState('')
  const [accounts] = useData('/accounting/trial-balance')
  const [d] = useData(`/accounting/journal?start=${from}&end=${to}&account=${account}&${bq}`)
  return (
    <Card title={account ? 'Account ledger' : 'Day book (all entries)'} extra={<div className="row">
      <Select2 label="Account" value={account} onChange={setAccount} options={[['', 'All accounts'], ...(accounts?.accounts || []).map((a) => [a.code, `${a.code} · ${a.name}`])]} />
      <input type="date" aria-label="From" value={from} onChange={(e) => e.target.value && setFrom(e.target.value)} />
      <input type="date" aria-label="To" value={to} onChange={(e) => e.target.value && setTo(e.target.value)} />
      {d && <button className="btn ghost sm" onClick={() => downloadCsv('ledger', d.rows)}>Export CSV</button>}</div>}>
      {!d ? <Loading /> : (
        <>
          {account && <div className="summary"><span>Opening balance<b>{signed(d.opening)}</b></span><span>Debit<b>{rs(d.debit)}</b></span><span>Credit<b>{rs(d.credit)}</b></span><span>Closing balance<b>{signed(d.closing)}</b></span></div>}
          {d.truncated && <div className="alert">Only the latest 5,000 lines are shown. Choose a shorter period.</div>}
          <Table size={20} rows={d.rows} empty="No entries in this period." columns={[
            ['Voucher', (r) => 'JV-' + r.entry], ['Date', (r) => fmtDate(r.day)], ['Details', (r) => <>{r.memo}<small>{r.branch}</small></>],
            ...(account ? [] : [['Account', (r) => r.name]]), ['Debit', (r) => money(r.debit)], ['Credit', (r) => money(r.credit)],
            ...(account ? [['Balance', (r) => signed(r.balance)]] : [])]} />
        </>
      )}
    </Card>
  )
}

function ContractProfit() {
  const { bq } = useApp()
  const [d] = useData(`/accounting/profitability?${bq}`)
  if (!d) return <Loading />
  const t = d.total
  return (
    <>
      <div className="stats">
        <Stat label="Cash price (principal)" value={rs(t.cash_price)} hint={`${t.contracts || 0} contracts`} />
        <Stat label="Markup" value={rs(t.markup)} hint={rs(t.realised_markup) + ' earned so far'} tone="cyan" />
        <Stat label="Outstanding" value={rs(t.outstanding)} hint={rs(t.collected) + ' collected'} tone="red" />
        <Stat label="Realized profit" value={rs(t.realised)} hint={rs(t.unrealised) + ' still to come'} tone="green" />
      </div>
      {t.unknown_cost > 0 && <div className="alert">⚠ {t.unknown_cost} contracts have no purchase cost (imported or typed by hand), so their profit is not counted.</div>}
      <Card title="Contract by contract" extra={<button className="btn ghost sm" onClick={() => downloadCsv('contract-profit', d.rows)}>Export CSV</button>}>
        <Table size={20} rows={d.rows} columns={[
          ['Contract', (r) => <><b>{r.number}</b><small>{r.customer}</small></>], ['Status', (r) => <Badge v={r.status} />],
          ['Cost', (r) => (r.cost == null ? '—' : rs(r.cost))], ['Principal', (r) => rs(r.cash_price)], ['Markup', (r) => rs(r.markup)],
          ['Total', (r) => rs(r.total)], ['Collected', (r) => rs(r.collected)], ['Outstanding', (r) => rs(r.outstanding)],
          ['Profit', (r) => (r.profit == null ? '—' : rs(r.profit))],
          ['Realized', (r) => (r.realised == null ? '—' : <b className={r.realised < 0 ? 'bad' : 'good'}>{rs(r.realised)}</b>)]]} />
        <p className="muted">Profit = total price − purchase cost. It is realized in proportion to the money collected. Late fees are shown separately in the ledger.</p>
      </Card>
    </>
  )
}

const TABS = [['tb', 'Trial balance', TrialBalance], ['journal', 'Ledger', Journal], ['profit', 'Contract profit', ContractProfit]]

export default function Accounting() {
  const [tab, setTab] = useState('tb')
  const View = TABS.find((t) => t[0] === tab)[2]
  return (
    <>
      <Head title="Accounting" sub="Double-entry books, posted automatically from sales, receipts, stock and expenses">
        <div className="tabs">{TABS.map(([k, l]) => <button key={k} className={k === tab ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}</div>
      </Head>
      <View />
    </>
  )
}
