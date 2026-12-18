import { useState } from 'react'
import { api, saveFile, toBase64 } from '../api'
import { Badge, Card, Head, Modal, Table, useApp, useData } from '../ui'

export function Import() {
  const { toast } = useApp()
  const [file, setFile] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const run = async (commit) => {
    setBusy(true)
    try {
      const r = await api('/import', { method: 'POST', body: { filename: file.name, data: await toBase64(file), commit } })
      setResult(r)
      if (r.saved) toast('Data imported')
    } catch (e) { toast(e.message, 'err'); setResult(null) }
    setBusy(false)
  }
  return (
    <>
      <Head title="Excel Import" sub="Bring existing customers and running installments into the system">
        <button className="btn ghost" onClick={() => saveFile('/import/template', 'qistpro-import.xlsx').catch((e) => toast(e.message, 'err'))}>⇣ Download template</button>
      </Head>
      <Card title="1. Choose the filled file">
        <input type="file" accept=".xlsx" onChange={(e) => { setFile(e.target.files[0] || null); setResult(null) }} />
      </Card>
      <Card title="2. Check, then import">
        <div className="row">
          <button className="btn ghost" disabled={!file || busy} onClick={() => run(false)}>Check file</button>
          <button className="btn" disabled={busy || !result || result.saved || result.errors.length > 0} onClick={() => run(true)}>Import now</button>
        </div>
        {result && (
          <>
            <p className="muted">{result.saved ? 'Imported' : 'Found'}: {result.customers} new customers, {result.contracts} contracts, {result.errors.length} errors.
              {result.errors.length > 0 && ' Fix every error; nothing is saved until the whole file is correct.'}</p>
            {result.errors.map((e) => <div key={e} className="bad">{e}</div>)}
          </>
        )}
      </Card>
    </>
  )
}

export function Backups() {
  const { toast } = useApp()
  const [d, reload] = useData('/backups')
  const [report, setReport] = useState(null)
  const test = async (name) => {
    try { setReport({ name, ...await api(`/backups/${name}/verify`, { method: 'POST' }) }); reload() } catch (e) { toast(e.message, 'err') }
  }
  return (
    <>
      <Head title="Database Backup" sub="Made and restore-tested automatically once a day while the server runs. The last 14 are kept.">
        <button className="btn" onClick={async () => {
          try {
            const r = await api('/backups', { method: 'POST' })
            toast(r.test.ok ? 'Backup created and restore test passed' : 'Backup created but the restore test FAILED', r.test.ok ? undefined : 'err'); reload()
          } catch (e) { toast(e.message, 'err') }
        }}>✚ Backup now</button>
      </Head>
      <Card>
        {d && !d.available && <p className="muted">This server uses PostgreSQL: use pg_dump or your host's backups.</p>}
        <Table rows={d?.items} empty="No backup yet." columns={[['File', (r) => <b>{r.name}</b>], ['Size', (r) => r.size_kb + ' KB'],
          ['Restore test', (r) => (r.test ? <><Badge v={r.test.ok ? 'passed' : 'failed'} /><small>{r.test.at}</small></> : 'Not tested')],
          ['', (r) => <div className="row">
            <button className="btn ghost sm" onClick={() => test(r.name)}>Test restore</button>
            <button className="btn ghost sm" onClick={() => saveFile('/backups/' + r.name, r.name).catch((e) => toast(e.message, 'err'))}>Download</button></div>]]} />
        <p className="muted">Keep a copy on another computer or USB too, together with the file backend/.doc-key (without it, uploaded documents cannot be opened). A backup on the same disk does not protect against disk failure.</p>
        <p className="muted">To restore: stop the app, then run "python restore.py" in the backend folder.</p>
      </Card>
      {report && (
        <Modal title={`Restore test: ${report.ok ? 'passed' : 'FAILED'}`} onClose={() => setReport(null)}>
          <p className="muted">{report.name} was restored into an empty database and checked.</p>
          {report.checks.map((c) => <div key={c.check} className="line"><span>{c.ok ? '✓' : '✕'} {c.check}</span><b className={c.ok ? 'good' : 'bad'}>{c.detail}</b></div>)}
        </Modal>
      )}
    </>
  )
}
