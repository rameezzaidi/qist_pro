import { useState } from 'react'
import { api, fetchBlob, fmtDate, rs, toBase64 } from '../api'
import { Card, Loading, Modal, Select2, useApp, useData } from '../ui'

const KINDS = [['photo', 'Customer photo'], ['cnic_front', 'CNIC front'], ['cnic_back', 'CNIC back'],
  ['guarantor_cnic', 'Guarantor CNIC'], ['agreement', 'Signed agreement'], ['other', 'Other']]

export function Documents({ customerId }) {
  const { toast, ask, user } = useApp()
  const [rows, reload] = useData(`/customers/${customerId}/files`)
  const [kind, setKind] = useState('cnic_front')
  const [view, setView] = useState(null)
  const run = async (work, done) => {
    try { await work(); if (done) { toast(done); reload() } } catch (e) { toast(e.message, 'err') }
  }
  const upload = (e) => {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    if (file.size > 3 * 1024 * 1024) return toast('File must be 3 MB or less', 'err')
    run(async () => api(`/customers/${customerId}/files`, { method: 'POST', body: { kind, filename: file.name, data: await toBase64(file) } }), 'File uploaded')
  }
  return (
    <Card title="Documents" extra={(
      <div className="row">
        <Select2 label="Document type" value={kind} onChange={setKind} options={KINDS} />
        <label className="btn sm">⇡ Upload<input type="file" accept="image/jpeg,image/png,application/pdf" onChange={upload} hidden /></label>
      </div>)}>
      {!rows ? <Loading /> : !rows.length ? <p className="muted">No documents yet. JPG, PNG or PDF up to 3 MB.</p> : (
        <div className="files">
          {rows.map((f) => (
            <div key={f.id} className="file">
              <b>{KINDS.find((k) => k[0] === f.kind)?.[1]}</b><small>{f.filename} · {fmtDate(f.at)}</small>
              <div className="row">
                <button type="button" className="btn ghost sm" onClick={() => run(async () => setView({ url: URL.createObjectURL(await fetchBlob('/files/' + f.id)), ...f }))}>View</button>
                {user.role === 'admin' && <button type="button" className="btn ghost sm danger" onClick={async () => await ask('This document will be removed for good.', { title: 'Delete this document?', tone: 'danger', ok: 'Delete' }) && run(() => api('/files/' + f.id, { method: 'DELETE' }), 'Deleted')}>Delete</button>}
              </div>
            </div>
          ))}
        </div>
      )}
      {view && (
        <Modal wide title={view.filename} onClose={() => { URL.revokeObjectURL(view.url); setView(null) }}>
          {view.mime === 'application/pdf' ? <iframe title={view.filename} src={view.url} className="preview" /> : <img alt={view.filename} src={view.url} className="preview" />}
          <div className="form-foot"><a className="btn" href={view.url} download={view.filename}>Download</a></div>
        </Modal>
      )}
    </Card>
  )
}

export function Agreement({ c, onClose }) {
  const { user } = useApp()
  const i = c.customer_info
  return (
    <Modal wide title="Installment agreement" onClose={onClose}>
      <div className="agreement printable">
        <h2>{user.tenant.name}</h2>
        <p>{user.tenant.address} {user.tenant.phone}</p>
        <h3>Installment Sale Agreement — {c.number}</h3>
        <p>This agreement is made on {fmtDate(c.sale_date)} between <b>{user.tenant.name}</b> (seller) and <b>{c.customer}</b>{i.father_name && ` s/o ${i.father_name}`}, CNIC {i.cnic}, mobile {i.phone}, address {i.address || '________'} (buyer).</p>
        <p>Item: <b>{c.item}</b>{c.serial_no && ` (serial / IMEI / chassis: ${c.serial_no})`}. Total price {rs(c.total_price)}, down payment {rs(c.down_payment)}.</p>
        <table>
          <thead><tr><th>#</th><th>Due date</th><th>Amount</th><th>Received / signature</th></tr></thead>
          <tbody>{c.installments.map((x) => <tr key={x.id}><td>{x.seq}</td><td>{fmtDate(x.due_date)}</td><td>{rs(x.amount)}</td><td /></tr>)}</tbody>
        </table>
        <ol>
          <li>The buyer will pay every installment on or before its due date. Late fees apply as per company policy.</li>
          <li>The buyer will not sell, pledge or transfer the item until the full price is paid.</li>
          <li>If the buyer fails to pay, the guarantor is responsible for the outstanding amount.</li>
          <li>The buyer confirms that the item was received in good condition.</li>
        </ol>
        <p><b>Guarantor:</b> {i.guarantor_name || '________'}, CNIC {i.guarantor_cnic || '________'}, phone {i.guarantor_phone || '________'}</p>
        <div className="signs"><span>Buyer</span><span>Guarantor</span><span>Seller</span></div>
      </div>
      <p className="muted">Sample wording only. Have a lawyer check the terms before real use.</p>
      <div className="form-foot"><button className="btn" onClick={() => print()}>Print agreement</button></div>
    </Modal>
  )
}
