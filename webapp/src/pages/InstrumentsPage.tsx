import './table.css'

export default function InstrumentsPage() {
  const rows = [
    { name: 'Bond A', isin: 'SE000000001', ccy: 'SEK', maturity: '2028-06-30' },
    { name: 'Bond B', isin: 'US000000002', ccy: 'USD', maturity: '2030-12-15' },
  ]

  return (
    <section className="panel">
      <h1>Instruments</h1>
      <div className="table-wrap">
        <table className="grid-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>ISIN</th>
              <th>Currency</th>
              <th>Maturity</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.isin}>
                <td>{r.name}</td>
                <td>{r.isin}</td>
                <td>{r.ccy}</td>
                <td>{r.maturity}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row actions">
        <button className="primary" disabled>New</button>
        <button disabled>Edit</button>
        <button disabled>Delete</button>
      </div>
    </section>
  )
}
