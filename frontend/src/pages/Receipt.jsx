import { fmtDate, rs } from '../api'
import { Modal, useApp } from '../ui'

export default function Receipt({ p, onClose }) {
  const { user } = useApp()
  return (
    <Modal title="Payment receipt" onClose={onClose}>
      <div className="receipt printable">
        <h2>{user.tenant.name}</h2>
        <p>{p.branch}{user.tenant.phone && ' · ' + user.tenant.phone}</p>
        <div className="amount">{rs(p.amount)}</div>
        {p.voided && <div className="void">VOID — {p.void_reason}</div>}
        <dl>
          {[['Receipt no.', p.receipt_no], ['Date', fmtDate(p.paid_on)], ['Customer', p.customer], ['CNIC', p.cnic],
            ['Contract', p.contract_number], ['Item', p.item], ['Method', p.method],
            ['Type', p.kind.replace('_', ' ')], ['Received by', p.received_by_name]].map(([k, v]) => (
            <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
          ))}
        </dl>
        <p className="sign">Signature: ____________________</p>
      </div>
      <div className="form-foot"><button className="btn" onClick={() => print()}>Print receipt</button></div>
    </Modal>
  )
}
