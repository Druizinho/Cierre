# Cierre - Conciliación Bancaria y Fiscal Multi-Banco

PWA para lectura determinista de estados de cuenta PDF (BDV `0102` y BDT `0175`) y generación de libros Excel bajo 13 códigos universales sobre un SaaS multi-tenant (`superadmin` -> `accounting_firm` -> `client_company`).

## Qué documento abrir según la tarea

| Tarea | Documento(s) |
| :--- | :--- |
| Parser PDF, códigos y libro Excel | [docs/CONTEXT.md](docs/CONTEXT.md) |
| Backend FastAPI, DB/RLS y API REST | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) + [0001_initial_schema.sql](supabase/migrations/0001_initial_schema.sql) |
| Frontend PWA, diseño y tokens CSS | [docs/DESIGN.md](docs/DESIGN.md) + [tokens.css](front/src/styles/tokens.css) |
| Fases, dependencias y pruebas E2E | [docs/PLAN_DE_ACCION.md](docs/PLAN_DE_ACCION.md) |

## Estructura

* `back/`: API FastAPI, parsers (`pdfplumber`, `pymupdf`) y exportador Excel (`openpyxl`).
* `front/`: PWA React 19 + Vite y tokens CSS.
* `supabase/migrations/`: Esquema PostgreSQL y políticas RLS.
* `formatos/`: Plantillas Excel maestras de referencia.
* `samples/`: Carpeta local ignorada por Git para PDFs de prueba.

## Seguridad

Nunca versionar extractos reales ni PDFs de prueba. `.gitignore` excluye `samples/`, `*.pdf`, `.env` y entornos locales.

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
