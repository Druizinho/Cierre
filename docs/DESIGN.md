# Sistema de Diseño UI/UX de la PWA

## 1. Identidad Visual, Reglas y Microinteracciones

Principio rector: **precisión financiera, calma visual y densidad legible**.
Identidad visual: **Papel Contable + Carbón** — superficies neutras cálidas con acento monocromo de tinta carbón, reservando el color exclusivamente para los datos contables y las alertas operativas.

* **Cero Emojis (Global):** Prohibido usar emojis o símbolos Unicode decorativos en UI, textos, logs o errores. Iconografía exclusiva de **`lucide-react`** (trazo `1.75px`).
* **Tipografía y Cifras Tabulares:** Fuente única **`Inter`** (`@fontsource/inter` offline). Aplicar `font-variant-numeric: tabular-nums` en montos `Bs`, cuentas, RIF, fechas `DD/MM/YYYY`, referencias y filas Excel. Tamaño mínimo legible: `12px` (`--text-xs`).
* **Convenciones de Tablas y Datos Financieros:**
  * Todas las columnas numéricas (`Movs`, `Monto Bs`, `Fila Excel`) van **alineadas a la derecha**.
  * Formato venezolano consistente (`1.234.567,89`) y signo explícito (`+` / `-`) o columna separada para que el color nunca sea el único indicador (WCAG 1.4.1).
  * En tablet/móvil, las tablas densas (`UnclassifiedRowsBanner`, `MonthlySummaryCard`, `SuperAdminPage`, historial) usan scroll horizontal con contenedor acotado y primera columna identificadora visible.
* **Better-UI y Accesibilidad:**
  * Press feedback: `transform: scale(0.96)` en `:active` (`150ms` `--ease-out`) acotado a **botones, toggles, chips e iconos clickeables** (no aplicar a tarjetas grandes ni filas de tabla); `:disabled` no escala.
  * Profundidad con `box-shadow` transparentes por capas (`--shadow-sm`, `--shadow-md`) y bordes de `1px`.
  * Radios concéntricos: `outer_radius = inner_radius + padding` (`--radius-sm: 6px`, `--radius-md: 8px`, `--radius-lg: 12px`, `--radius-xl: 16px`).
  * Contraste **WCAG AA** verificado en todas las superficies claras y oscuras, `:focus-visible` nítido con `--border-focus` y soporte total a `@media (prefers-reduced-motion: reduce)`.

## 2. Tokens Semánticos (Claro / Oscuro)

Soporta Modo Claro (predeterminado, **Papel Contable**) y Modo Oscuro (`data-theme="dark"`, **Carbón Cálido**). Definición completa (incluyendo escalas de tipografía, espaciado y radios) en [`../front/src/styles/tokens.css`](../front/src/styles/tokens.css).

| Rol | Variables clave | Claro | Oscuro |
| :--- | :--- | :--- | :--- |
| **Superficies** | `--bg-app`, `--bg-surface`, `--bg-subtle`, `--bg-hover` | `#f8f7f4` / `#ffffff` / `#f1efe9` / `#e8e5dd` | `#111110` / `#1a1918` / `#242321` / `#2e2c29` |
| **Bordes** | `--border-default`, `--border-subtle`, `--border-strong`, `--border-focus` | `#e4e1d8` / `#eeebe3` / `#c9c4b8` / `#18181b` | `#2e2d2a` / `#232220` / `#44423d` / `#f4f4f5` |
| **Tipografía** | `--text-primary`, `--text-secondary`, `--text-muted` | `#18181b` / `#44403c` / `#66615b` | `#f4f4f5` / `#b8b5ae` / `#949088` |
| **Acento (Carbón)** | `--accent-primary`, `--accent-primary-hover`, `--text-on-accent`, `--accent-soft` | `#18181b` / `#27272a` / `#ffffff` / `7%` | `#f4f4f5` / `#e4e4e7` / `#111110` / `10%` |
| **Crédito** | `--color-credit`, `--color-credit-bg` | Teal `#0f766e` / `10%` | Teal `#2dd4bf` / `12%` |
| **Débito** | `--color-debit`, `--color-debit-bg` | Carmesí `#be123c` / `9%` | Carmesí `#fb7185` / `12%` |
| **Alerta** | `--color-warning`, `--color-warning-bg`, `--color-warning-border` | Ámbar `#b45309` / `#fefce8` / `#d97706` | Ámbar `#fbbf24` / `12%` / `45%` |
| **Sistema UI** | `--color-success`, `--color-error`, `--color-info`, `--bg-overlay` | `#15803d` / `#b91c1c` / `#1d4ed8` / `45%` | `#4ade80` / `#f87171` / `#60a5fa` / `65%` |

## 3. Pantallas, Componentes y Estados

Contenedor principal acotado a `--container-max: 1120px` centrado con padding responsivo. `AuthContext` protege las rutas y redirige por rol (`superadmin` -> `/admin`, `accounting_firm` -> `/companies`; `client_company` diferido a Fase 4).

* **`LoginPage` (`/login`):** Acceso Supabase Auth sin registro abierto. Logo + `FileSpreadsheet`, inputs con toggle `Eye`/`EyeOff` y botón `Iniciar sesión` con carga inline.
* **`SuperAdminPage` (`/admin`):** KPIs globales, tabla de firmas contables (Nombre, RIF, correo, estado `Activa`/`Inactiva`, toggle de activación) y modal (`--bg-overlay` + `--radius-xl`) de alta de firma + admin inicial.
* **`CompaniesPage` (`/companies`):** Buscador por Razón Social/RIF, toggle de tema y `+ Nueva Empresa Cliente`. Tarjetas con Razón Social, RIF (`tabular-nums`), badge banco/cuenta, último período y enlace `Abrir Mesa de Trabajo` (`ArrowRight`).
* **`CompanyWorkspace` (`/companies/:id`):** Flujo vertical operativo:
  1. **Cabecera:** Volver (`ArrowLeft`), Razón Social, RIF y cuenta.
  2. **`PdfDropzone`:** Carga `.pdf`, período editable, progreso en RAM y badge de banco SUDEBAN autodetectado + total de movimientos.
  3. **`UnclassifiedRowsBanner` (condicional):** Visible si `unclassified_rows_count > 0`. Icono `AlertTriangle`, aviso para revisar Columna I del Excel y tabla (`tabular-nums`): Fila Excel, Fecha, Referencia, Concepto, Monto (`Bs`) y Categoría (`OTROS_EGRESOS`/`OTROS_CREDITOS`).
  4. **`MonthlySummaryCard`:** KPIs de Entradas (`LIQ_POS`, `PAGO_MOVIL`, `ABONO_INT`, `OTROS_CREDITOS`), Total Salidas, botón `Descargar Excel (.xlsx)` (`Download`) y tabla de 2 columnas (`Concepto/Código` | `Monto Bs`) con las 11 filas (`41..52`) de `2_Conciliacion_Fiscal` definidas en [CONTEXT.md](CONTEXT.md).
  5. **Historial:** Período, banco, PDF original, movimientos/alertas, fecha y descargas (`.xlsx` y `.pdf`).

### Estados Transversales Obligatorios

* **Estados vacíos (*Empty states*):** Mensaje claro + acción directa (ej. firma sin empresas -> `+ Nueva Empresa Cliente`; empresa sin cierres -> foco en `PdfDropzone`; búsqueda sin resultados -> limpiar filtro).
* **Carga (*Loading*):** Skeletons sobre `--bg-subtle` en tablas y listados; carga inline en botones de acción sin desplazar el layout.
* **Errores y sin conexión:** Usar `--color-error` / `--color-error-bg` (nunca `--color-debit`) para PDFs corruptos, fallos de validación o errores HTTP. Como `/api/*` usa `NetworkOnly`, mostrar un banner discreto de estado sin conexión cuando `navigator.onLine === false` o falle la red.

## 4. Configuración PWA

* `vite-plugin-pwa`: `manifest.webmanifest` (`Cierre Contable`, `display: "standalone"`, `background_color: "#f8f7f4"`, `theme_color: "#18181b"`, iconos sin emojis).
* `<meta name="theme-color">` sincronizado al cambiar tema (`#f8f7f4` en modo claro, `#111110` en modo oscuro) para mantener integrada la barra superior del navegador/PWA.
* Caché: pre-caché de `JS`, `CSS` e `Inter`; llamadas a `/api/*` con **`NetworkOnly`**.
