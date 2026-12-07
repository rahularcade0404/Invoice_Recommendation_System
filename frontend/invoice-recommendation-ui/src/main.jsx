import React from 'react';
import { createRoot } from 'react-dom/client';
import 'devextreme/dist/css/dx.light.css';
import './styles.css';
import AppLayout from './layout/AppLayout';
import InvoiceRecommendations from './pages/InvoiceRecommendations';

createRoot(document.getElementById('root')).render(
  <AppLayout title="Achievement / Invoice Recommendations">
    <InvoiceRecommendations />
  </AppLayout>
);
