# Contexto Contable, Dominio Fiscal y Reglas Multi-Banco

## 1. Contexto y Marco Normativo (SENIAT - SUDEBAN)

Plataforma para firma contable venezolana que procesa mensualmente extractos PDF extensos (7 a 40+ páginas) de clientes comerciales. Bajo el cruce **SENIAT - SUDEBAN** (Art. 134 del Código Orgánico Tributario), los abonos bancarios se contrastan contra ingresos brutos en IVA (Forma 99030), IGTF e ISLR; el contador debe determinar exactamente: (1) cuánto ingresó y por qué concepto (POS, Pago Móvil, Transferencias/Créditos Inmediatos, intereses) y (2) cuánto salió en gastos deducibles y cargas fiscales (comisiones, mantenimiento, IGTF 2%, retenciones ISLR).

## 2. Alcance Actual vs. Módulo en Pausa

| Módulo | Estado | Roles | Alcance |
| :--- | :--- | :--- | :--- |
| **Estados de Cuenta (PDF -> Excel)** | **Activo** | `accounting_firm`, `superadmin` | Carga de PDFs de cualquier banco venezolano (calibrado BDV y BDT), 13 códigos universales, libro `.xlsx` de 3 hojas, alertas y respaldo en nube. |
| **Reportes Z, Cierres POS y Ventas** | **En Pausa** | `client_company`, `accounting_firm` | Reportes Z diarios, cierres POS, bitácora Pago Móvil y cuadre contra `CONTROL_CONCILIACION_FISCAL_SENIAT.xlsx`. Diferido; rol `client_company` modelado en SaaS. |

## 3. Principios de Negocio (Invariantes)

1. **Clasificación 100% Determinista (Sin IA ni OCR):** Reglas exactas de texto, tipo de operación y prioridad estricta en Python, replicadas en fórmulas Excel. Sin alucinaciones.
2. **Inmunidad de Signo:** Montos en valor absoluto (`>= 0`). Naturaleza definida solo por columna o `op_type` (`ND` vs `NC`), absorbiendo negativos BDV (`-6.839,00`) o columnas `Débito`/`Crédito` BDT.
3. **Independencia de Saldos (`SI`):** Filas de saldo anterior (`SI`) se ignoran al clasificar flujos. Celda `$C$4` (`Saldo Inicial`) en Hoja 1 queda editable en `0,00 Bs` (o valor informativo del PDF) sin bloquear reportes.
4. **Alerta de Filas sin Categoría:** Si un movimiento cae en `OTROS_CREDITOS` u `OTROS_EGRESOS` por concepto desconocido, se marca en Excel y se reporta en la web (fila exacta, fecha, concepto y monto) para revisión en **Columna I**.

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
| `COMISION_PM_BDV` | Comisión Pago Móvil Mismo Banco / C2P | Pago Móvil mismo banco o C2P. *(Identificador `COMISION_PM_BDV` bloqueado por compatibilidad con fórmulas del Cuadro Abuela)*. |
| `COMISION_TRANSF` | Comisión Transferencias y Créditos Inmediatos | Transferencias salientes, `COM. CR. INM.`, pagos a otros bancos/terceros, LBTR, cámara o errores. |
| `COMISION_POS` | Comisión Punto de Venta | Comisiones descontadas por lotes POS (TDD, TDC, Maestro, Electron, afiliación POS). |
| `COMISION_OTRA` | Otras Comisiones / Intereses Sobregiro | Comisiones restantes e intereses por sobregiro. |
| `MTO_CTA` | Mantenimiento de Cuenta y Canales | Mantenimiento mensual, canal virtual y emisión de estado de cuenta. |
| `IGTF_IMPUESTO` | IGTF 2% e Impuestos Bancarios | IGTF (2%), impuestos por internet y cargos tributarios. |
| `RET_ISLR` | Retención ISLR 5% sobre Intereses | Retenciones de ISLR sobre intereses liquidados (anticipo fiscal). |
| `OTROS_EGRESOS` | Otros Egresos (Fallback / Salidas) | Transferencias/créditos inmediatos salientes (`ND`), pagos a proveedores/servicios (ej. `PAGO FOSPUCA`), `N/D POS`. Alerta si concepto es desconocido. |

## 5. Mapeo Verificado con PDFs Reales

### 5.1. Banco de Venezuela (BDV - SUDEBAN `0102`)
Cuenta `0102****7885` (`CYBER CAFE BROTHERS 2015, C.A.`), **39 páginas, 604 transacciones**. Descripciones multilínea, débitos negativos y referencias de 13 dígitos con ceros iniciales (`0120200010268`).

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
Cuenta `0175-****-**-*****4041` (`CYBER BROTHER 3000 C.A.`), **7 páginas, 154 débitos y 76 créditos (230 movimientos)**. Tabla de 7 columnas (`Fecha | Referencia | Código | Descripción | Débito | Crédito | Saldo`). El prefijo homónimo `CR. INM.` se desambigua por `NC` vs `ND`.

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

## 6. Contrato Excel (3 Hojas, Carta Horizontal `fitToWidth=1`)

* **`1_Movimientos_Diarios` (`A..J`):** `#`, `Fecha`, `Nro. Referencia` (formato texto `@` para ceros iniciales), `Concepto / Descripción del Banco`, `Tipo Op.`, `Débito`, `Crédito`, `Saldo Acumulado`. **Columna I (`Cambiar Categoría - Manual`)**: desplegable con los 13 códigos. **Columna J (`Categoría Contable`)**: `=IF(I8<>"", I8, "<CODIGO_DETECTADO>")` (prioriza Columna I sin romper fórmulas).
* **`2_Cuadro_Abuela` (`A..J`):** Compacta fechas activas con `MIN` (`A8`) y `AGGREGATE(15,6,...)` (`A9:A38`). Suma movimientos con `SUMIFS` sobre Columna J de Hoja 1. **Desglose de 11 Filas:**
  1. `COMISION_PM_OTROS` (Comisión Pago Móvil Otros Bancos / VDG)
  2. `COMISION_PM_BDV` (Comisión Pago Móvil Mismo Banco / C2P)
  3. `COMISION_TRANSF` (Comisión Transferencias / Crédito Inmediato)
  4. `COMISION_POS` (Comisión Punto de Venta TDD/TDC)
  5. `COMISION_OTRA` (Otras Comisiones / Intereses Sobregiro)
  6. **Subtotal Comisiones Bancarias**
  7. `MTO_CTA` (Mantenimiento de Cuenta / Canal Virtual)
  8. `IGTF_IMPUESTO` (Impuestos Bancarios / IGTF 2%)
  9. `RET_ISLR` (Retención ISLR 5% sobre Intereses)
  10. **TOTAL COMISIONES Y GASTOS BANCARIOS DEDUCIBLES DEL MES** (Comisiones + Mantenimiento)
  11. **TOTAL CARGOS BANCARIOS Y FISCALES DEL MES** (Deducibles + IGTF + Retención ISLR)
* **`3_Guia_Uso_Diario` (`A..D`):** Guía rápida integrada sobre Columna I, inmunidad de signo y el desglose de 11 filas.
