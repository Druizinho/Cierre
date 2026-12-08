# Cierre - Conciliación Bancaria y Fiscal Multi-Banco

PWA para lectura determinista de estados de cuenta PDF (BDV `0102` y BDT `0175`) y generación de libros Excel bajo 13 códigos universales sobre un SaaS multi-tenant (`superadmin` -> `accounting_firm` -> `client_company`).

## Qué documento abrir según la tarea

| Tarea | Documento(s) |
| :--- | :--- |
| Parser PDF, códigos y libro Excel | [docs/CONTEXT.md](docs/CONTEXT.md) |
| Backend FastAPI, DB/RLS y API REST | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) + [0001_initial_schema.sql](supabase/migrations/0001_initial_schema.sql) |
| Frontend PWA, diseño y tokens CSS | [docs/DESIGN.md](docs/DESIGN.md) + [tokens.css](front/src/styles/tokens.css) |
| Fases, dependencias y pruebas E2E | [docs/PLAN_DE_ACCION.md](docs/PLAN_DE_ACCION.md) |

## Arquitectura y Funcionalidades Actuales

* **SaaS Multi-Tenant y Roles:** Jerarquía `superadmin` -> `accounting_firm` -> `client_company` respaldada por autenticación JWT de Supabase y aislamiento por `firm_id` (RLS).
* **Gestión SuperAdmin y Firmas Contables:** Panel CRUD completo para administrar firmas contables (`accounting_firm`) y sus usuarios.
* **Gestión de Empresas (`Companies`):** CRUD completo de empresas cliente (`client_company`) asociadas a cada firma contable.
* **Espacio de Trabajo por Empresa (2 pestañas):**
  * **Procesamiento por lotes (Batch Upload):** Carga de múltiples extractos PDF en una sola operación.
  * **Documentos en Base de Datos:** Listado persistido en la tabla `generated_statements` de Supabase (disponible tras recargar la página).
* **Descargas desde Supabase Storage:** Generación de URLs firmadas temporales (`SIGNED_URL_EXPIRES_IN`) para descargar tanto el libro generado (`.xlsx`) como el extracto original (`.pdf`).
* **Parsers Deterministas Multi-Banco:** Soporte nativo para Banco de Venezuela (`BDV` / código SUDEBAN `0102`) y Banco Digital de los Trabajadores (`BDT` / código SUDEBAN `0175`).
* **Exportación Excel con Fórmulas Dinámicas:** Generación del libro contable con hoja `2_Conciliacion_Fiscal` usando fórmulas Excel dinámicas bajo los 13 códigos universales.

## Estructura

* `back/`: API FastAPI, parsers (`pdfplumber`, `pymupdf`) y exportador Excel (`openpyxl`).
* `front/`: PWA React 19 + Vite, configuración SPA (`front/vercel.json`) y tokens CSS.
* `supabase/migrations/`: Esquema PostgreSQL y políticas RLS.
* `formatos/`: Plantillas Excel maestras de referencia.
* `samples/`: Carpeta local ignorada por Git para PDFs de prueba.
* `render.yaml`: Manifiesto de despliegue del backend en Render.
* `.env.example` y `front/.env.example`: Plantillas de variables de entorno para desarrollo local y producción.

## Seguridad

Nunca versionar extractos reales, PDFs de prueba ni credenciales. `.gitignore` excluye `samples/`, `*.pdf`, `.env`, `front/.env` y entornos locales (manteniendo `.env.example` y `front/.env.example` versionados como plantillas).

## Levantar el servidor local

### 1. Variables de entorno

Copia las plantillas y completa tus credenciales de Supabase:

```powershell
Copy-Item .env.example .env
Copy-Item front\.env.example front\.env
```

### 2. Instalación inicial (solo la primera vez)

Backend (desde `back/`):

```powershell
cd back
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Frontend (desde `front/`):

```powershell
cd front
npm install
```

### 3. Ejecución en desarrollo

Necesitas **dos terminales** abiertas:

#### Terminal 1: Backend (en `back/`, puerto 8000)

```powershell
cd back
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --port 8000
```

#### Terminal 2: Frontend (en `front/`, puerto 5173)

```powershell
cd front
npm run dev
```

Luego abre en tu navegador:
* Aplicación: `http://localhost:5173`
* Documentación API (Swagger): `http://127.0.0.1:8000/docs`
* Health check: `http://127.0.0.1:8000/api/health`

## Guía de Despliegue en Producción

### Backend en Render (`render.yaml`)

El repositorio incluye `render.yaml` en la raíz para desplegar la API FastAPI como Web Service en Render con la siguiente configuración:

* **Root Directory (`rootDir`):** `back`
* **Build Command (`buildCommand`):** `pip install -r requirements.txt`
* **Start Command (`startCommand`):** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
* **Health Check Path:** `/api/health`

#### Variables de entorno requeridas en Render

Configura estas variables en el panel **Environment** del servicio en Render (sin comillas ni secretos en el repositorio):

| Variable | Descripción | Ejemplo / Valor |
| :--- | :--- | :--- |
| `SUPABASE_URL` | URL del proyecto en Supabase | `https://your-project-ref.supabase.co` |
| `SUPABASE_ANON_KEY` | Clave pública `anon` de Supabase | `your-supabase-anon-key` |
| `SUPABASE_SERVICE_ROLE_KEY` | Clave privada `service_role` para DB y Storage en backend | `your-supabase-service-role-key` |
| `SUPABASE_JWT_SECRET` | Secreto JWT de Supabase para validar sesiones | `your-supabase-jwt-secret` |
| `STORAGE_BUCKET` | Bucket de Supabase Storage para `.pdf` y `.xlsx` | `statements-files` |
| `SIGNED_URL_EXPIRES_IN` | Tiempo de expiración (en segundos) de URLs firmadas | `3600` |
| `CORS_ORIGINS` | Orígenes permitidos separados por coma (las barras `/` finales se eliminan automáticamente) | `https://tu-app.vercel.app` |

### Frontend en Vercel (`front/vercel.json`)

Crea un proyecto en Vercel conectado al repositorio con los siguientes ajustes:

* **Root Directory:** `front`
* **Framework Preset:** `Vite`
* **Build Command:** `npm run build`
* **Output Directory:** `dist`
* **SPA Routing:** El archivo `front/vercel.json` configura el rewrite de rutas deep-link hacia `/index.html` para que la navegación SPA no devuelva 404 al recargar.

#### Variables de entorno requeridas en Vercel

Configura estas variables en **Project Settings -> Environment Variables** en Vercel:

| Variable | Descripción | Ejemplo / Valor |
| :--- | :--- | :--- |
| `VITE_SUPABASE_URL` | URL del proyecto en Supabase | `https://your-project-ref.supabase.co` |
| `VITE_SUPABASE_ANON_KEY` | Clave pública `anon` de Supabase | `your-supabase-anon-key` |
| `VITE_API_BASE_URL` | URL pública del servicio backend desplegado en Render | `https://cierre-contable-api.onrender.com` |

### Checklist de Enlace Cruzado (Vercel <-> Render)

1. Despliega el backend en Render usando `render.yaml` y verifica que `GET /api/health` responda HTTP `200`.
2. Copia la URL pública asignada por Render (por ejemplo, `https://cierre-contable-api.onrender.com`) y configúrala en `VITE_API_BASE_URL` en Vercel (sin slash `/` al final).
3. Despliega el frontend en Vercel y copia su dominio público (por ejemplo, `https://tu-app.vercel.app`).
4. En Render, actualiza `CORS_ORIGINS` con el dominio exacto de Vercel (por ejemplo, `https://tu-app.vercel.app`; puedes añadir varios separados por coma si usas dominios personalizados o preview, y el backend limpiará espacios y `/` finales).
5. Reinicia o redespliega el servicio en Render si actualizaste `CORS_ORIGINS` manualmente para aplicar la nueva lista de orígenes permitidos.
6. Inicia sesión en la app desplegada, abre una empresa, verifica el listado en **Documentos en Base de Datos** y prueba la descarga de archivos `.xlsx` y `.pdf`.

## Subir cambios a GitHub

El repositorio ya tiene configurado el remoto `origin` (`https://github.com/Druizinho/Cierre.git`) en la rama `main`.

### Primer push (repositorio sin commits)

```bash
git status
git add .
git commit -m "chore: initial project structure"
git push -u origin main
```

### Siguientes actualizaciones

```bash
git status
git add .
git commit -m "feat: descripcion breve del cambio"
git push
```
