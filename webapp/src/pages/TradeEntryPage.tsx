import { useEffect, useState } from 'react'
import './trade.css'
import { parseAmountFlex } from '../lib/amount'
import { counterparties, currencies, portfolios, products } from '../mocks/mockData'

export default function TradeEntryPage() {
  const [form, setForm] = useState({
    portfolio: '',
    branch: '',
    counterparty: '',
    product: '',
    currency: 'SEK',
    amount: '',
    startDate: '',
    endDate: '',
    rate: '',
    dealType: 'Loan',
    rateType: 'Fixed',
    frequency: 'At Maturity',
    dayCount: 'A/360',
  })

  function update<K extends keyof typeof form>(key: K, value: string) {
    setForm((f) => ({ ...f, [key]: value }))
  }

  useEffect(() => {
    if (!form.portfolio && portfolios.length) {
      setForm((f) => ({ ...f, portfolio: portfolios[0].name, branch: portfolios[0].branch }))
    }
  }, [])

  function onAmountBlur() {
    const { value, normalized } = parseAmountFlex(form.amount)
    if (value !== null) setForm((f) => ({ ...f, amount: normalized }))
  }

  function onPortfolioChange(name: string) {
    const p = portfolios.find((x) => x.name === name)
    setForm((f) => ({ ...f, portfolio: name, branch: p?.branch ?? '' }))
  }

  return (
    <section className="panel">
      <h1>Trade Entry Form</h1>
      <div className="trade-layout">
        <div className="left-col">
          <div className="group">
            <div className="group-title">Branch (auto)</div>
            <div className="grid">
        <label>
          <span>Portfolio</span>
          <select value={form.portfolio} onChange={(e) => onPortfolioChange(e.target.value)}>
            {portfolios.map((p) => (
              <option key={p.name} value={p.name}>{p.name}</option>
            ))}
          </select>
        </label>
        <label>
          <span>Branch</span>
          <input value={form.branch} onChange={(e) => update('branch', e.target.value)} placeholder="Auto from portfolio" />
        </label>
        <label>
          <span>Counterparty</span>
          <select value={form.counterparty} onChange={(e) => update('counterparty', e.target.value)}>
            <option value="" disabled>Select…</option>
            {counterparties.map((c) => (
              <option key={c.name} value={c.name}>{c.name}</option>
            ))}
          </select>
        </label>
            </div>
          </div>

          <div className="group">
            <div className="grid">
              <label>
                <span>Amount</span>
                <input value={form.amount} onChange={(e) => update('amount', e.target.value)} onBlur={onAmountBlur} placeholder="t.ex. 1,5m (1500)" />
              </label>
              <label>
                <span>Rate Type</span>
                <select value={form.rateType} onChange={(e) => update('rateType', e.target.value)}>
                  <option>Fixed</option>
                  <option>Float</option>
                </select>
              </label>
              <label>
                <span>Product</span>
                <select value={form.product} onChange={(e) => update('product', e.target.value)}>
                  <option value="" disabled>Select…</option>
                  {products.map((p) => (
                    <option key={p.code} value={p.code}>{p.name}</option>
                  ))}
                </select>
              </label>
              <label>
                <span>Interest Rate (%)</span>
                <input value={form.rate} onChange={(e) => update('rate', e.target.value)} />
              </label>
              <label>
                <span>Frequency</span>
                <select value={form.frequency} onChange={(e) => update('frequency', e.target.value)}>
                  <option>At Maturity</option>
                  <option>Monthly</option>
                  <option>Quarterly</option>
                </select>
              </label>
            </div>
            <div className="row daycount">
              <span>Day Count</span>
              {['A/360','A/365','30/360'].map((dc) => (
                <label key={dc} className={form.dayCount===dc? 'chip active':'chip'}>
                  <input type="radio" name="daycount" checked={form.dayCount===dc} onChange={() => update('dayCount', dc)} />
                  {dc}
                </label>
              ))}
              <label className="chip disabled">
                <input type="checkbox" disabled /> BTB
              </label>
            </div>
          </div>
        </div>

        <div className="right-col">
          <div className="group">
            <div className="grid compact">
              <label>
                <span>Deal Currency</span>
                <select value={form.currency} onChange={(e) => update('currency', e.target.value)}>
                  {currencies.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </label>
              <div className="segmented">
                <span>Deal Type</span>
                {['Loan','Deposit'].map((t) => (
                  <button key={t} className={form.dealType===t? 'seg active':'seg'} onClick={() => update('dealType', t)}>{t}</button>
                ))}
              </div>
            </div>
          </div>

          <div className="group">
            <div className="dates-grid">
              <label>
                <span>Trade Date</span>
                <input type="date" value={form.startDate} onChange={(e) => update('startDate', e.target.value)} />
              </label>
              <div className="row wrap">
                {['O/N','T/N'].map((x) => (
                  <button key={x} className="chip-btn">{x}</button>
                ))}
              </div>
              <label>
                <span>Value Date</span>
                <input type="date" value={form.endDate} onChange={(e) => update('endDate', e.target.value)} />
              </label>
              <div className="row wrap">
                {['S/1M','S/2M'].map((x) => (
                  <button key={x} className="chip-btn">{x}</button>
                ))}
              </div>
              <label>
                <span>Maturity Date</span>
                <input type="date" value={form.endDate} onChange={(e) => update('endDate', e.target.value)} />
              </label>
              <div className="row wrap">
                {['S/3M','S/1Y'].map((x) => (
                  <button key={x} className="chip-btn">{x}</button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="row actions">
        <button className="primary" disabled>Submit Trade</button>
        <button disabled>Show today's trades</button>
      </div>
    </section>
  )
}
