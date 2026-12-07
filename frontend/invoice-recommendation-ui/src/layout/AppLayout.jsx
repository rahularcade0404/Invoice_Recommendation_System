import React from 'react';
import { Menu } from 'lucide-react';

export default function AppLayout({ title, children }) {
  return (
    <div className="app">
      <header className="app-header">
        <Menu size={20} />
        <strong className="logo">Astemo</strong>
        <span className="crumb">{title}</span>
      </header>
      {/* sidebar removed: content now uses the full width */}
      <main className="app-main">{children}</main>
    </div>
  );
}