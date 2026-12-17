import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, fmtDate } from '../api'
import { Badge, Card, Form, Head, Modal, Table, useApp, useData } from '../ui'

export default function Serials() {
  const { bq, user, branches, branch, toast } = useApp()
  const go = useNavigate()
  const [rows, reload] = useData('/units?' + bq)
  const [products] = useData('/products')
  const [open, setOpen] = useState(false)
  const here = user.branch_id || Number(branch) || branches[0]?.id
  return (
    <>
      <Head title="IMEI / Serial Tracking" sub="Search a number to see where that piece is and who bought it">
        <button className="btn" disabled={!products?.length || !branches.length} onClick={() => setOpen(true)}>✚ Register serials</button>
      </Head>
      <Card>
        <Table rows={rows} size={15} empty="No IMEI or serial registered yet." onRow={(r) => r.contract_id && go('/contracts/' + r.contract_id)} columns={[
          ['IMEI / serial', (r) => <b>{r.serial}</b>], ['Product', (r) => r.product], ['Branch', (r) => r.branch],
          ['Status', (r) => <Badge v={r.status} />], ['Sold to', (r) => (r.customer ? <>{r.customer}<small>{r.contract}</small></> : '—')],
          ['Added', (r) => fmtDate(r.added_on)]]} />
      </Card>
      {open && (
        <Modal title="Register serials for pieces already in stock" onClose={() => setOpen(false)}>
          <Form initial={{ branch_id: here }} fields={[['product_id', 'Product', 'select', products.map((p) => [p.id, `${p.name} (${p.sku})`])],
            ['branch_id', 'Branch', 'select', branches.map((b) => [b.id, b.name])], ['serials', 'IMEI / serial numbers (one per line)', 'textarea']]}
            submit={async (b) => {
              const r = await api('/units', { method: 'POST', body: { ...b, product_id: Number(b.product_id), branch_id: Number(b.branch_id) } })
              toast(r.added + ' serials saved'); setOpen(false); reload()
            }} />
        </Modal>
      )}
    </>
  )
}
