import './admin.css'

export default function AdminPage() {
  return (
    <section className="panel">
      <h1>Admin</h1>
      <div className="grid">
        <div className="card">
          <h2>Portfolios</h2>
          <p>Manage portfolio list and branches.</p>
          <button disabled>Open</button>
        </div>
        <div className="card">
          <h2>Counterparties</h2>
          <p>Manage counterparties and currencies.</p>
          <button disabled>Open</button>
        </div>
        <div className="card">
          <h2>Products</h2>
          <p>Configure product mapping rules.</p>
          <button disabled>Open</button>
        </div>
      </div>
    </section>
  )
}
