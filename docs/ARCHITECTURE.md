# Arquitectura Técnica SaaS y Pipeline Multi-Banco

> Dominio contable, mapeos y contrato Excel en [CONTEXT.md](./CONTEXT.md). Diseño UI en [DESIGN.md](./DESIGN.md).

## 1. Decisiones Arquitectónicas

1. **Multi-Banco (Strategy Pattern):** Detección automática por código SUDEBAN o encabezado del PDF, delegación al parser del banco y normalización hacia 13 códigos universales ([CONTEXT.md](./CONTEXT.md)).
2. **En RAM + Archivo y Fila Resumen:** PDFs procesados en memoria. Se suben `.pdf` y `.xlsx` a **Supabase Storage** y se inserta **1 fila resumen** en `generated_statements` (totales JSONB y filas en alerta), sin guardar transacciones individuales en BD.
3. **Aislamiento 3 Niveles:** `superadmin` -> `accounting_firm` -> `client_company` con **RLS** en PostgreSQL y validación JWT `RS256` (JWKS) en FastAPI.

## 2. Stack Tecnológico

| Capa | Tecnología | Propósito |
| :--- | :--- | :--- |
| **Frontend** | React 19 + TypeScript + Vite | PWA para firmas contables y superadmin. |
| **UI / Iconos** | CSS Variables + `lucide-react` + `@fontsource/inter` | Claro/oscuro, cifras tabulares e iconos SVG sin emojis. |
| **Auth Front** | Axios + `@supabase/supabase-js` | Sesión JWT e interceptores Bearer. |
| **Backend** | Python 3.10+ + FastAPI + Uvicorn + Pydantic v2 | Pipeline PDF en RAM, clasificación, Excel y API REST. |
| **PDF / Excel** | `pdfplumber` + `PyMuPDF` (`fitz`) + `openpyxl` | Extracción de texto/tablas y libro `.xlsx` dinámico. |
| **Datos** | Supabase (PostgreSQL 15+ RLS + Auth + Storage) | Autenticación `RS256`, multi-tenancy y archivos privados. |

## 3. Módulos del Monorepo

* `docs/`: SSoT (`CONTEXT.md`, `ARCHITECTURE.md`, `DESIGN.md`, `PLAN_DE_ACCION.md`) y plantillas `.xlsx`.
* `supabase/migrations/`: DDL y políticas RLS en [0001_initial_schema.sql](../supabase/migrations/0001_initial_schema.sql).
* `back/app/`: `main.py`, `core/` (`config.py`, `auth.py`, `supabase_client.py`), `parsers/` (`detector.py`, `base.py`, `bdv.py`, `bdt.py`, `generic.py`, `classifier.py`), `exporters/excel_exporter.py`, `routers/` (`firms.py`, `companies.py`, `statements.py`), `schemas/statement.py`.
* `back/tests/`: `test_detector.py`, `test_bdv_parser.py`, `test_bdt_parser.py`, `test_classifier.py`, `test_excel_exporter.py`.
* `front/src/`: `api/`, `context/AuthContext`, `pages/` (`LoginPage`, `SuperAdminPage`, `CompaniesPage`, `CompanyWorkspace`), `components/`, `styles/`.

## 4. Pipeline Multi-Banco (4 Pasos en RAM)

1. **`BankDetector` (`detector.py`):** Lee páginas 1–2 buscando código SUDEBAN (`0102` BDV, `0175` BDT, `0134` Banesco, `0105` Mercantil, `0108` BBVA Provincial, `0172` Bancamiga, `0191` BNC) o encabezado (`BDVenlinea`, `Banco de Venezuela`, `Banco Digital de los Trabajadores`, `Banco Bicentenario`). Devuelve `DetectedBank`.
2. **`BankStatementParser` (`base.py`, `bdv.py`, `bdt.py`, `generic.py`):** `parse(pdf_bytes) -> ParsedStatement` emite `list[NormalizedTransaction]` (`tx_date: date`, `reference: str` con ceros iniciales, `description: str`, `op_type: SI|ND|NC`, `debit_amount: Decimal >= 0`, `credit_amount: Decimal >= 0`, `balance: Decimal | None`). `GenericTableParser` habilita nuevos bancos por configuración.
3. **`UniversalClassifier` (`classifier.py`):** Asigna uno de los 13 códigos universales con prioridad estricta y marca `requires_review = True` en fallbacks desconocidos.
4. **`ExcelExporter` (`excel_exporter.py`):** Genera 3 hojas con límite dinámico `end_row = max(657, 7 + len(transactions) + 20)` propagado a `SUMIFS`, `MIN` y `AGGREGATE(15,6,...)`. Retorna `.xlsx` en bytes, `totals_summary` y `unclassified_rows_detail`.

## 5. Base de Datos, RLS y Storage

DDL completo (`user_role` enum, 4 tablas, índices, 3 funciones `SECURITY DEFINER`, 6 políticas RLS) en [0001_initial_schema.sql](../supabase/migrations/0001_initial_schema.sql). FastAPI valida tokens JWT `RS256` vía JWKS antes de consultar o firmar URLs.

| Tabla | Propósito | Claves / Reglas | Aislamiento RLS |
| :--- | :--- | :--- | :--- |
| `accounting_firms` | Tenants (firmas) | `id` PK, `is_active` | `superadmin` total; firma lee solo su `id` (`current_user_firm_id()`). |
| `client_companies` | Empresas clientes | `firm_id` FK, `UNIQUE(firm_id, rif)` | `superadmin`/`accounting_firm` por `firm_id`; `client_company` solo lectura por `company_id`. |
| `user_profiles` | Perfil (`auth.users`) | `id` FK, `role`, `firm_id`, `company_id` | Cada usuario lee el propio; `superadmin` lee todos. |
| `generated_statements` | Historial (1 fila/doc) | `firm_id` FK, `company_id` FK, JSONB | `superadmin` total; `accounting_firm` aislado por `firm_id`. |

* **Storage (`statements-files`):** Bucket privado con URLs firmadas temporales:
  * `{firm_id}/{company_id}/{timestamp}_{period_slug}/original.pdf`
  * `{firm_id}/{company_id}/{timestamp}_{period_slug}/ESTADO_DE_CUENTA_{rif}_{bank_code}_{period_slug}.xlsx`

## 6. Contratos API REST (FastAPI)

| Método | Ruta | Rol Permitido | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Público | Verificación de estado de la API y parsers cargados. |
| `GET` / `POST` | `/api/firms` | `superadmin` | Listar y crear firmas contables (tenants). |
| `PATCH` | `/api/firms/{firm_id}` | `superadmin` | Activar, desactivar o actualizar datos de una firma. |
| `GET` / `POST` | `/api/companies` | `accounting_firm` | Listar y crear empresas clientes pertenecientes a la firma autenticada. |
| `PATCH` | `/api/companies/{company_id}` | `accounting_firm` | Actualizar RIF, razón social o banco predeterminado de la empresa. |
| `POST` | `/api/statements/process` | `accounting_firm` | Recibe `company_id`, `period_label` y archivo `.pdf` (`multipart/form-data`). Autodetecta banco, procesa en RAM, genera `.xlsx`, sube ambos archivos a Storage, inserta fila en `generated_statements` y devuelve resumen + alertas + URL de descarga. |
| `GET` | `/api/statements?company_id=...` | `accounting_firm` | Lista el historial de estados de cuenta procesados para la empresa cliente. |
| `GET` | `/api/statements/{id}/download?file_type=xlsx\|pdf` | `accounting_firm` | Emite URL firmada temporal de Supabase Storage (o stream seguro) validando `firm_id`. |
