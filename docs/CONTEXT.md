# Contexto Contable, Dominio Fiscal y Reglas Multi-Banco

## 1. Contexto y Marco Normativo (SENIAT - SUDEBAN)

Plataforma para firma contable venezolana que procesa mensualmente extractos PDF extensos (7 a 40+ páginas) de clientes comerciales. Bajo el cruce **SENIAT - SUDEBAN** (Art. 134 del Código Orgánico Tributario), los abonos bancarios se contrastan contra ingresos brutos en IVA (Forma 99030), IGTF e ISLR; el contador debe determinar exactamente: (1) cuánto ingresó y por qué concepto (POS, Pago Móvil, Transferencias/Créditos Inmediatos, intereses) y (2) cuánto salió en gastos deducibles y cargas fiscales (comisiones, mantenimiento, IGTF 2%, retenciones ISLR).

## 2. Alcance Actual vs. Módulo en Pausa

| Módulo | Estado | Roles | Alcance |
| :--- | :--- | :--- | :--- |
| **Estados de Cuenta (PDF -> Excel)** | **Activo** | `accounting_firm`, `superadmin` | Carga de PDFs multibanco venezolanos (calibrado BDV `0102`, BDT `0175`, Bancamiga `0172`), 13 códigos universales, libro `.xlsx` de 4 hojas, buscador de alertas y respaldo en nube. |
| **Reportes Z, Cierres POS y Ventas** | **En Pausa** | `client_company`, `accounting_firm` | Reportes Z diarios, cierres POS, bitácora Pago Móvil y cuadre contra `CONTROL_CONCILIACION_FISCAL_SENIAT.xlsx`. Diferido; rol `client_company` modelado en SaaS. |

## 3. Principios de Negocio (Invariantes)

1. **Clasificación 100% Determinista (Sin IA ni OCR):** Reglas exactas de texto, tipo de operación y prioridad estricta en Python, replicadas en fórmulas Excel. Sin alucinaciones.
2. **Inmunidad de Signo:** Montos en valor absoluto (`>= 0`). Naturaleza definida solo por columna o `op_type` (`ND` vs `NC`), absorbiendo negativos BDV (`-6.839,00`) o columnas `Débito`/`Crédito` de BDT y Bancamiga.
3. **Independencia de Saldos (`SI`):** Filas de saldo anterior (`SI`) y saldos de línea se excluyen al clasificar flujos. Celda `$C$4` (`Saldo Inicial`) en Hoja 1 queda libre/no bloqueante sin afectar reportes.
4. **Alerta de Filas sin Categoría:** Si un movimiento cae en `OTROS_CREDITOS` u `OTROS_EGRESOS` por concepto desconocido, se resalta en ámbar (`#FEF3C7`) en **Columna H**, se audita en `3_Otros_Egresos` y se reporta en la web (fila exacta, fecha, concepto y monto) para revisión en **Columna H**.

## 4. Los 13 Códigos Contables Universales

### A. Ingresos / Créditos (4 Códigos)

| Código | Nombre Contable | Alcance |
| :--- | :--- | :--- |
| `LIQ_POS` | Liquidación Punto de Venta | Cierres de lote POS (TDD Maestro, Visa/Mastercard Debit, Electron, TDC). |
| `PAGO_MOVIL` | Pago Móvil y Transferencias Recibidas | Pago Móvil (P2P/P2C/C2P), transferencias de terceros y créditos inmediatos entrantes (`NC`). |
| `ABONO_INT` | Abono de Intereses | Liquidación y abono de intereses bancarios. |
| `OTROS_CREDITOS` | Otros Créditos (Fallback) | Abonos sin regla específica. Genera alerta manual. |

### B. Egresos, Comisiones e Impuestos / Débitos (9 Códigos)

| Código | Nombre Contable | Alcance |
| :--- | :--- | :--- |
| `COMISION_PM_OTROS` | Comisión Pago Móvil Otros Bancos / VDG | Pago Móvil a otros bancos o Ventanilla Digital / VDG (`0,30%` + `COM.ADM VDG`). |
| `COMISION_PM_BDV` | Comisión Pago Móvil Mismo Banco / C2P | Pago Móvil mismo banco o C2P. *(Identificador `COMISION_PM_BDV` bloqueado por compatibilidad con fórmulas del Cuadro de Conciliacion Fiscal)*. |
| `COMISION_TRANSF` | Comisión Transferencias y Créditos Inmediatos | Transferencias salientes, `COM. CR. INM.`, pagos a otros bancos/terceros, LBTR, cámara o errores. |
| `COMISION_POS` | Comisión Punto de Venta | Comisiones descontadas por lotes POS (TDD, TDC, Maestro, Electron, afiliación POS). |
| `COMISION_OTRA` | Otras Comisiones / Intereses Sobregiro | Comisiones restantes e intereses por sobregiro. |
| `MTO_CTA` | Mantenimiento de Cuenta y Canales | Mantenimiento mensual, canal virtual y emisión de estado de cuenta. |
| `IGTF_IMPUESTO` | IGTF 2% e Impuestos Bancarios | IGTF (2%), impuestos por internet y cargos tributarios. |
| `RET_ISLR` | Retención ISLR 5% sobre Intereses | Retenciones de ISLR sobre intereses liquidados (anticipo fiscal). |
| `OTROS_EGRESOS` | Otros Egresos (Fallback / Salidas) | Transferencias/créditos inmediatos salientes (`ND`), pagos a proveedores/servicios (ej. `PAGO FOSPUCA`), `N/D POS`. Alerta si concepto es desconocido. |

## 5. Mapeo Verificado con PDFs Reales

### 5.1. Banco de Venezuela (BDV - SUDEBAN `0102`)
Cuenta `0102****7885` (Empresa cliente de referencia BDV), **39 páginas, 604 transacciones**. Descripciones multilínea, débitos negativos y referencias de 13 dígitos con ceros iniciales (`0120200010268`).

| Concepto PDF BDV | Op. | Código Universal | Alerta |
| :--- | :--- | :--- | :--- |
| `COM MANTENIMIENTO DE CUENTA` | `ND` | `MTO_CTA` | No |
| `ABONO INTERESES LIQUIDACION CU` | `NC` | `ABONO_INT` | No |
| `RETENCION IMPUESTO SOBRE LA RE` | `ND` | `RET_ISLR` | No |
| `PAGOMOVIL OTROS BANCOS ...` | `NC` | `PAGO_MOVIL` | No |
| `PAGOMOVIL BDV ...` | `NC` | `PAGO_MOVIL` | No |
| `PAGO RECIBIDO OTROS BANCOS ...` | `NC` | `PAGO_MOVIL` | No |
| `COMISION PAGOMOVILBDV` | `ND` | `COMISION_PM_OTROS` | No |
| `COBRO COMISION PAG MOVIL BDV A` | `ND` | `COMISION_PM_BDV` | No |
| `COM PAGO OTR BCOS JUR JUR` | `ND` | `COMISION_TRANSF` | No |
| `COM PAGO OTRAS CTAS JUR NAT` | `ND` | `COMISION_TRANSF` | No |
| `COM PAGO OTRAS CTAS JUR JUR` | `ND` | `COMISION_TRANSF` | No |
| `COM ERROR TRANS OTR BCOS EMP N` | `ND` | `COMISION_TRANSF` | No |
| `PAGO IMPUESTOS INTERNET` | `ND` | `IGTF_IMPUESTO` | No |
| `PAGO A TERCEROS BDV ...` | `ND` | `OTROS_EGRESOS` | Si (Destino/proveedor) |
| `PAGO A OTROS BANCOS ...` | `ND` | `OTROS_EGRESOS` | Si (Destino/proveedor) |
| `PAGO FOSPUCA` | `ND` | `OTROS_EGRESOS` | No (Servicio identificado) |

### 5.2. Banco Digital de los Trabajadores / Bicentenario (BDT - SUDEBAN `0175`)
Cuenta `0175-****-**-*****4041` (Empresa cliente de referencia BDT), **7 páginas, 154 débitos y 76 créditos (230 movimientos)**. Tabla de 7 columnas (`Fecha | Referencia | Código | Descripción | Débito | Crédito | Saldo`). El prefijo homónimo `CR. INM.` se desambigua por `NC` vs `ND`.

| Concepto PDF BDT | Op. | Código Universal | Alerta |
| :--- | :--- | :--- | :--- |
| `POS T/M ...` / `POS T/E ...` / `POS T/C ...` | `NC` | `LIQ_POS` | No |
| `COM POS ABO. MAE...` / `COM POS ABO. ELE...` / `COM POS ABON. AF...` | `ND` | `COMISION_POS` | No |
| `CR. INM. ...` | `NC` | `PAGO_MOVIL` | No |
| `CR. INM. ...` | `ND` | `OTROS_EGRESOS` | Si (Transferencia saliente) |
| `COM. CR. INM. ...` | `ND` | `COMISION_TRANSF` | No |
| `PAG.VDG BDT/S7B/CNX ...` | `ND` | `OTROS_EGRESOS` | Si (Pago saliente VDG) |
| `COM.VDG BDT/S7B/CNX ...` | `ND` | `COMISION_PM_OTROS` | No |
| `COM.ADM VDG BDT/...` | `ND` | `COMISION_PM_OTROS` | No |
| `MANT AFIL CANAL VIRT ...` | `ND` | `MTO_CTA` | No |
| `CARGO EMISION EDO DE CUENTA` | `ND` | `MTO_CTA` | No |
| `PAGO/INT ...` / `INTERESES` | `NC` | `ABONO_INT` | No |
| `RETENCION DE INTERESES` | `ND` | `RET_ISLR` | No |
| `INTERESES POR SOBREGIRO` | `ND` | `COMISION_OTRA` | No |
| `N/D POS MAESTRO ...` | `ND` | `OTROS_EGRESOS` | No (POS) / Si si desconocido |

## 6. Contrato Excel (4 Hojas, Carta Horizontal `fitToWidth=1`)

* **`1_Movimientos_Diarios` (`A..I`):** `Nro.`, `Fecha` (`DD/MM/YYYY`), `Referencia` (formato texto `@` para ceros iniciales), `Descripcion del Movimiento (<BANCO>)`, `Mov` (`SI`/`ND`/`NC`), `Debito (Bs)`, `Credito (Bs)`. **Columna H (`Categoria Manual (Opcional)`)**: desplegable con los 13 códigos y relleno ámbar (`#FEF3C7`) en filas con alerta. **Columna I (`[AUTO] Categoria Contable`)**: `=IF(LEN(TRIM(H8))>0,TRIM(H8),"<CODIGO_DETECTADO>")` (prioriza Columna H sin romper fórmulas y se expande dinámicamente si el período supera las 650 filas base).
* **`2_Conciliacion_Fiscal` (`A..I`):** Compacta fechas activas con `MIN` (`A8`) y `SMALL`/`COUNTIF` (`A9:A38`, compatible con Excel 2016+ sin `AGGREGATE` ni operador `@`). Suma movimientos con `SUMIFS` inmunes al signo sobre Columna I de Hoja 1. **Desglose (Filas 41..54):**
  1. `COMISION_PM_OTROS` (Comisión Pago Móvil Otros Bancos / VDG)
  2. `COMISION_PM_BDV` (Comisión Pago Móvil Mismo Banco / C2P)
  3. `COMISION_TRANSF` (Comisión Transferencias / Crédito Inmediato)
  4. `COMISION_POS` (Comisión Punto de Venta TDD/TDC)
  5. `COMISION_OTRA` (Otras Comisiones / Intereses Sobregiro)
  6. **Subtotal Comisiones Bancarias** (`Fila 47`)
  7. `MTO_CTA` (Mantenimiento de Cuenta / Canal Virtual, `Fila 48`)
  8. `IGTF_IMPUESTO` (Impuestos Bancarios / IGTF 2%, `Fila 49`)
  9. `RET_ISLR` (Retención ISLR 5% sobre Intereses - anticipo fiscal, `Fila 50`)
  10. **TOTAL COMISIONES Y GASTOS BANCARIOS DEDUCIBLES DEL MES** (Comisiones + Mantenimiento + IGTF, `Fila 51`)
  11. **TOTAL CARGOS BANCARIOS Y FISCALES DEL MES** (Deducibles + Retención ISLR, `Fila 52`)
  12. `OTROS_EGRESOS` (`Fila 53`) y **TOTAL COLUMNA H** (`Fila 54 = E49 + E53`)
* **`3_Otros_Egresos` (`A..I`):** Pestaña de auditoría vinculada en vivo a `1_Movimientos_Diarios` (Columna I) para cada cargo clasificado inicialmente como `OTROS_EGRESOS`, mostrando su `Fila Hoja 1` exacta, KPIs superiores (`C4`, `F4`, `I4`, `F5`, `I5`) y conciliación directa con `2_Conciliacion_Fiscal!E53` (incluye fila de respaldo cuando no hay cargos `OTROS_EGRESOS`).
* **`4_Guia_Uso_Diario` (`A..D`):** Manual operativo actualizado de 8 pasos sobre la estructura de 4 pestañas, procesamiento multibanco con capacidad >650 filas, buscador web y reclasificación en Columna H, auditoría en vivo en `3_Otros_Egresos`, catálogo de los 13 códigos universales, inmunidad de signo y lectura fiscal del Cuadro de Conciliacion Fiscal.
