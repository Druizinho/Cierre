# Plan de Acción Ejecutable

Hoja de ruta en 3 fases activas y 1 diferida, con dependencias y criterios cuantitativos de aceptación.

## Fase 1: Monorepo y Motor Multi-Banco (`back/`)

* [x] **1.1. Estructura y Dependencias:** Organizar `back/`, `front/` y plantillas en `formatos/` (`FORMATO_ESTADO_DE_CUENTA_BDV.xlsx`, `ESTADO_DE_CUENTA_BDV_DATOS_OCT2026.xlsx`, `CONTROL_CONCILIACION_FISCAL_SENIAT.xlsx`). Instalar `back/requirements.txt`:
  `fastapi`, `uvicorn[standard]`, `pdfplumber`, `pymupdf`, `openpyxl`, `pydantic`, `python-multipart`, `pytest`, `httpx`, `supabase`, `pyjwt[crypto]`.
* [x] **1.2. Pipeline y Excel:** Implementar `BankDetector`, `BDVParser` (`0102`), `BDTParser` (`0175`), `UniversalClassifier` y `ExcelExporter` según [ARCHITECTURE.md (Pipeline Multi-Banco)](ARCHITECTURE.md) y [CONTEXT.md (Códigos, Mapeos y Excel)](CONTEXT.md).
* [x] **1.3. Pruebas Unitarias y Aceptación (`back/tests/`):**
  * **BDV (`0102`):** Extrae exactamente **603 movimientos netos BDV + fila SI** (PDF de 39 páginas) y cuadra las 11 filas de `2_Conciliacion_Fiscal`.
  * **BDT (`0175`):** Extrae exactamente **230 movimientos (154 débitos / 76 créditos)** (PDF de 7 páginas) y clasifica POS, VDG, `CR. INM.` (`NC`/`ND`), mantenimiento, intereses e impuestos.
  * **Excel:** Libros `.xlsx` abren sin errores de fórmula en configuración Carta Horizontal (`fitToWidth=1`).

## Fase 2: Supabase SaaS, Storage y FastAPI

* [x] **2.1. Base de Datos y RLS:** Aplicar [0001_initial_schema.sql](../supabase/migrations/0001_initial_schema.sql), crear `superadmin` y firma de prueba según [ARCHITECTURE.md (Esquema SQL y RLS)](ARCHITECTURE.md).
* [x] **2.2. Storage:** Configurar bucket privado `statements-files` y URLs firmadas temporales según [ARCHITECTURE.md (Storage)](ARCHITECTURE.md).
* [x] **2.3. JWT y Endpoints:** Validar JWT `RS256` vía JWKS (`core/auth.py`) e implementar routers `firms.py`, `companies.py` y `statements.py` según [ARCHITECTURE.md (Contratos API REST)](ARCHITECTURE.md).
* [x] **2.4. Tests de Integración:** Validar aislamiento RLS/rol y flujo de upload con `TestClient` y mocks.

## Fase 3: PWA React 19 End-to-End (`front/`)

* [ ] **3.1. Base y Tokens:** Configurar Vite + React 19 + TypeScript con `vite-plugin-pwa`, `@fontsource/inter`, `lucide-react`, `axios`, `@supabase/supabase-js`. Integrar [`../front/src/styles/tokens.css`](../front/src/styles/tokens.css) y cumplir [DESIGN.md (Reglas Visuales y PWA)](DESIGN.md) con cero emojis en `front/`.
* [ ] **3.2. Auth y Pantallas:** Implementar `AuthContext`, `LoginPage`, `SuperAdminPage`, `CompaniesPage` y `CompanyWorkspace` (`PdfDropzone`, `UnclassifiedRowsBanner`, `MonthlySummaryCard`, historial) según [DESIGN.md (Pantallas y Componentes)](DESIGN.md).
* [ ] **3.3. Verificación E2E:**
  * **BDV:** Login -> seleccionar empresa BDV -> subir PDF -> validar 604 tx, resumen, alertas y descarga `.xlsx`.
  * **BDT:** Seleccionar empresa BDT -> subir PDF -> validar autodetección `0175`, 230 tx (154 débitos / 76 créditos), resumen POS/VDG y descarga `.xlsx`.
  * **Recálculo vivo:** Editar una celda de Columna I en Excel / LibreOffice Calc y comprobar recálculo automático de `2_Conciliacion_Fiscal`.

## Fase 4: Expansión Futura (Diferida)

* [ ] **4.1. 5 Bancos SUDEBAN:** Parsers sobre `GenericTableParser` para Banesco (`0134`), Mercantil (`0105`), BBVA Provincial (`0108`), Bancamiga (`0172`) y BNC (`0191`).
* [ ] **4.2. Reportes Z (`client_company`):** Carga diaria basada en `CONTROL_CONCILIACION_FISCAL_SENIAT.xlsx` y cruce contra extractos bancarios.
