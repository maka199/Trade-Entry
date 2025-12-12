export type Portfolio = { name: string; branch: string }
export type Counterparty = { name: string }
export type Product = { code: string; name: string }

export const portfolios: Portfolio[] = [
  { name: 'Alpha Fund', branch: 'STO' },
  { name: 'Beta Fund', branch: 'LDN' },
]

export const counterparties: Counterparty[] = [
  { name: 'Counterparty A' },
  { name: 'Counterparty B' },
]

export const products: Product[] = [
  { code: 'DEP', name: 'Deposit' },
  { code: 'LOAN', name: 'Loan' },
  { code: 'BOND', name: 'Fixed Income' },
]

export const currencies = ['SEK', 'EUR', 'USD', 'GBP']
