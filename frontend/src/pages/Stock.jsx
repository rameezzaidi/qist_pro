import { useState } from 'react'
import { api, downloadCsv, fmtDate, rs } from '../api'
import { Badge, Card, Form, Head, Modal, Stat, Table, useApp, useData } from '../ui'

const opt = { required: false }

export default function Products() {
  const { bq, user, branches, branch, toast } = useApp()
  const [tab, setTab] = useState('products')
  const [rows, reload] = useData('/products?' + bq)
  const [history, reloadHistory] = useData('/stock/movements?' + bq)
  const [modal, setModal] = useState(null)
  const [suppliers] = useData('/suppliers')
  const admin = user.role === 'admin'

  const done = (msg) => { toast(msg); setModal(null); reload(); reloadHistory() }
  const send = (url, body, method = 'POST') => api(url, { method, body })
  const branchOpts = branches.map((b) => [b.id, b.name])
  const productOpts = (rows || []).map((p) => [p.id, `${p.name} (${p.sku})`])
  const here = user.branch_id || Number(branch) || branches[0]?.id
  const stockForm = (p) => ({ product_id: p?.id ?? rows?.[0]?.id, branch_id: here })
  const ids = (b) => ({ ...b, product_id: Number(b.product_id), ...(b.branch_id && { branch_id: Number(b.branch_id) }) })
  const low = rows?.filter((p) => p.active && p.level !== 'in_stock').length || 0

  return (
    <>
      <Head title="Products & Stock" sub="Catalogue, branch-wise quantity and full stock history">
        <div className="tabs">
          <button className={tab === 'products' ? 'on' : ''} onClick={() => setTab('products')}>Products</button>
          <button className={tab === 'history' ? 'on' : ''} onClick={() => setTab('history')}>Stock history</button>
        </div>
        {admin && <button className="btn" onClick={() => setModal({ type: 'product', row: { active: true, min_stock: 2, warranty_months: 0 } })}>✚ Product</button>}
        {!!rows?.length && <button className="btn" onClick={() => setModal({ type: 'in' })}>⇣ Stock in</button>}
        {!!rows?.length && admin && branches.length > 1 && <button className="btn ghost" onClick={() => setModal({ type: 'transfer' })}>⇄ Transfer</button>}
        {!!rows?.length && admin && <button className="btn ghost" onClick={() => setModal({ type: 'adjust' })}>± Adjust</button>}
      </Head>
      <div className="stats">
        <Stat label="Products" value={rows?.length ?? '…'} hint="In catalogue" />
        <Stat label="Units in stock" value={rows?.reduce((s, p) => s + p.stock, 0) ?? '…'} hint={branch || user.branch_id ? 'This branch' : 'All branches'} tone="cyan" />
        <Stat label="Stock value" value={rs(rows?.reduce((s, p) => s + p.stock_value, 0))} hint="At latest cost price" tone="green" />
        <Stat label="Low / out of stock" value={low} hint="At or below minimum" tone="red" />
      </div>
      {tab === 'products' ? (
        <Card extra={<button className="btn ghost sm" onClick={() => downloadCsv('stock', (rows || []).map((p) => ({
          sku: p.sku, name: p.name, category: p.category, brand: p.brand, stock: p.stock, cost: p.cost_price, sale: p.sale_price })))}>Export CSV</button>}>
          <Table rows={rows} onRow={admin ? (r) => setModal({ type: 'product', row: r }) : undefined} columns={[
            ['Product', (r) => <><b>{r.name}</b><small>{r.sku}{!r.active && ' · inactive'}</small></>],
            ['Category', (r) => <>{r.category || '—'}<small>{r.brand}</small></>],
            ['Cost', (r) => rs(r.cost_price)], ['Sale price', (r) => rs(r.sale_price)],
            ['Warranty', (r) => (r.warranty_months ? r.warranty_months + ' months' : '—')],
            ['Stock', (r) => <b>{r.stock}</b>], ['Level', (r) => <Badge v={r.level} />]]} />
        </Card>
      ) : (
        <Card>
          <Table rows={history} size={15} columns={[
            ['Date', (r) => fmtDate(r.at)], ['Product', (r) => r.product], ['Branch', (r) => r.branch],
            ['Type', (r) => <Badge v={r.kind} />], ['Qty', (r) => <b className={r.qty < 0 ? 'bad' : 'good'}>{r.qty > 0 ? '+' : ''}{r.qty}</b>],
            ['Supplier / note', (r) => [r.party, r.note].filter(Boolean).join(' · ') || '—'], ['By', (r) => r.user_name]]} />
        </Card>
      )}

      {modal?.type === 'product' && (
        <Modal wide title={modal.row.id ? 'Edit product' : 'New product'} onClose={() => setModal(null)}>
          <Form initial={modal.row} fields={[['name', 'Product name'], ['sku', 'SKU / code'], ['category', 'Category', 'text', null, opt],
            ['brand', 'Brand', 'text', null, opt], ['cost_price', 'Cost price (Rs)', 'number'], ['sale_price', 'Sale price (Rs)', 'number'],
            ['warranty_months', 'Warranty (months)', 'number'], ['min_stock', 'Minimum stock alert', 'number'], ['active', 'Active', 'checkbox']]}
            submit={async (b) => { await send(modal.row.id ? '/products/' + modal.row.id : '/products', b, modal.row.id ? 'PUT' : 'POST'); done('Product saved') }} />
        </Modal>
      )}
      {modal?.type === 'in' && (
        <Modal title="Stock in (purchase)" onClose={() => setModal(null)}>
          <Form initial={{ ...stockForm(), qty: 1, unit_cost: rows[0].cost_price }}
            derive={(name, val) => (name === 'product_id' ? { unit_cost: rows.find((p) => p.id === Number(val))?.cost_price } : null)}
            fields={[['product_id', 'Product', 'select', productOpts], ['branch_id', 'Branch', 'select', branchOpts],
              ['qty', 'Quantity', 'number'], ['unit_cost', 'Cost per unit (Rs)', 'number'],
              ['supplier_id', 'Supplier (adds to ledger)', 'select', [['', 'Not from a listed supplier'], ...(suppliers || []).map((s) => [s.id, s.name])], opt], ['note', 'Invoice no. / note', 'text', null, opt], ['serials', 'IMEI / serial numbers (one per line, optional)', 'textarea', null, opt]]}
            submit={async (b) => { await send('/stock/in', { ...ids(b), supplier_id: Number(b.supplier_id) || null }); done('Stock added') }} />
        </Modal>
      )}
      {modal?.type === 'adjust' && (
        <Modal title="Adjust stock" onClose={() => setModal(null)}>
          <p className="muted">Use a minus quantity for damage or shortage, a plus quantity for extra stock found.</p>
          <Form initial={stockForm()} fields={[['product_id', 'Product', 'select', productOpts], ['branch_id', 'Branch', 'select', branchOpts],
            ['qty', 'Quantity (+ / −)', 'text'], ['note', 'Reason'], ['serials', 'IMEI / serials (if tracked)', 'textarea', null, opt]]}
            submit={async (b) => { await send('/stock/adjust', { ...ids(b), qty: Number(b.qty) }); done('Stock adjusted') }} />
        </Modal>
      )}
      {modal?.type === 'transfer' && (
        <Modal title="Transfer between branches" onClose={() => setModal(null)}>
          <Form initial={{ product_id: rows[0].id, from_branch: branches[0].id, to_branch: branches[1].id, qty: 1 }}
            fields={[['product_id', 'Product', 'select', productOpts], ['qty', 'Quantity', 'number'],
              ['from_branch', 'From', 'select', branchOpts], ['to_branch', 'To', 'select', branchOpts], ['note', 'Note', 'text', null, opt], ['serials', 'IMEI / serials being sent (if tracked)', 'textarea', null, opt]]}
            submit={async (b) => {
              await send('/stock/transfer', { ...ids(b), from_branch: Number(b.from_branch), to_branch: Number(b.to_branch) })
              done('Stock transferred')
            }} />
        </Modal>
      )}
    </>
  )
}
