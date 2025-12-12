import { Outlet } from 'react-router-dom'
import './App.css'
import NavTabs from './components/NavTabs'

export default function App() {
  return (
    <div className="app-root">
      <header className="app-header">
        <div className="brand">Trade Entry</div>
        <NavTabs />
      </header>
      <main className="app-main">
        <Outlet />
      </main>
      <footer className="app-footer">v0.1 • UI prototype</footer>
    </div>
  )
}
