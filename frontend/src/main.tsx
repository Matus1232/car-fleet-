import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
// Písmo Inter je súčasťou appky (súbory z npm balíčka), nesťahuje sa z Google Fonts.
// Obsahuje aj latin-ext, takže č, ť, ž a ostatné slovenské znaky sú v rovnakom písme.
import '@fontsource-variable/inter'
import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
