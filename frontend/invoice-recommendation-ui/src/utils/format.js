export const PALETTE = ['#2f80ed', '#e8710f', '#f0a500', '#128c7e', '#3a7bd5', '#4d7c0f', '#7c3aed'];

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
export const qty = (n) => nf.format(n || 0);
export const compact = (n) => new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 }).format(n || 0);
export const pct = (n) => `${(n || 0).toFixed(1)}%`;
