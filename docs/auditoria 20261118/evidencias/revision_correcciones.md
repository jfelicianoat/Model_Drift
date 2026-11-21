# Revisión independiente de las correcciones — Model_Drift 0.5.0 (19-nov-2026)

## Comprobaciones ejecutadas
Todo con `AI_OS_CONNECT_DIR` vacío.
- `pytest tests` → **446 pasan**. CORRECCIONES dice 445.
- `ruff` y `mypy` limpios.
- Pruebas de auditoría originales → **23/23**. T23 pasa aquí porque no hay fichero de Core; con Core instalado falla, como declara CORRECCIONES.
- Sondas propias, solo con el Broker simulado. Están en el scratchpad de la sesión, no en el proyecto.

## Filas que resisten
Implementación leída y prueba citada adecuada:
- H-02, H-04 (`invocacion.py:145-150`), H-05, H-06/H-07, H-08, H-09, H-10, H-11, H-13, H-14, H-19.
- H-21: regla nueva e interruptor.
- H-22: el juez da dirección solo si está calibrado (`test_h22_*`).
- H-23, H-24, H-26.
- B-6.
- E-1 en el camino feliz.

H-27 y B-5 están bien tratados como externos (ver R-8).

## Hallazgos

| Id | Evidencia | Gravedad | Corrección propuesta | Cómo comprobarla |
|---|---|---|---|---|
| R-1 | **Cancelar durante el sondeo se contabiliza como fallo del modelo.** `_poll` lanza `BrokerError(code="CANCELLED")` (`broker_client/invocacion.py:290-292`), `invoke` lo convierte en un resultado sin salida y `_invocar` (`runner/ejecucion.py`) lo cuenta en `failed_invocations` y en `execution_success_rate`. Sondas: (a) cancelar durante la 1.ª invocación deja la tirada en `failed` (no en `aborted`), con `execution_success_rate=0` y sin poder reanudarla; (b) cancelar a mitad de un caso deja la candidata `aborted`, y al compararla sale **«Bloqueado: json-1 dejó de producir salida»**. Como casi todo el tiempo de una tirada se pasa sondeando, esto es lo que pasa casi siempre al pulsar «Cancelar» o cerrar la ventana | **Alta** | Tratar `CANCELLED` como no-invocación: no contarla en fallos, no guardarla como repetición (o guardarla marcada) y fijar `aborted_reason` en ese momento. Lo mismo al cerrar | Prueba: tirada con tarea que no termina, cancelada en el sondeo → `aborted`, sin `CANCELLED` en `errors`, y al compararla con una base idéntica no sale `blocked` |
| R-2 | **Reanudar se salta la autorización de Core.** `_reanudar` no llama a `core.authorize_run` (solo lo hace `run()`), pero CLI y ventana pasan `core=config.core_client()`. `_recorrer` vuelve a enviar el recibo `accepted` de un `run_id` que ya se cerró como `cancelled`/`failed_terminal`. Contradice el README: «solo arranca con un ALLOW» | Media | Llamar a `authorize_run` (y fijar `client.priority`) también al reanudar. Decidir con Core cómo se reabre un recibo cerrado | Prueba con `FakeCore` en DENY: reanudar no envía nada al Broker |
| R-3 | **Reanudar pierde el presupuesto.** `budget_usd` no se guarda en el manifiesto y `cmd_reanudar`/`reanudar_tirada` construyen `RunConfig` sin él (`cli.py:459-467`, `gui/ejecucion.py:260-267`). Una tirada cortada por «presupuesto agotado» se reanuda **sin tope** | Media | Sellar `budget_usd` en el manifiesto y reutilizarlo (o pedir uno nuevo) al reanudar | T18 + reanudar: vuelve a pararse al llegar al tope |
| R-4 | **«No aplica» fuera de la proporción permite concluir con casi nada medido.** Sonda: 1 caso medible + 7 que exigen `function_calling` sin comprobar, con modelos idénticos → `pass`, «Sin cambios relevantes», sin ningún aviso en el veredicto. Con `medibles=0`, `evaluate_policy` omite la regla (`if total_cases and …`). Fue la decisión C-9, pero falta salvaguarda | Media | Mínimo de casos medibles (p. ej. `MIN_CASES_CERTIFIED`) para dar `pass`, o razón visible «solo N de M casos medibles» | La sonda da `indeterminado` o un `pass` con aviso |
| R-5 | **Datos anteriores a 0.5.0.** Comparar dos tiradas de 0.4.7 sigue con los defectos antiguos: latencias de fallos dentro de `values` (H-02) y sin `execution_success_rate`, así que `block_on_new_failures` nunca salta. Nada lo avisa. En Core, `publish_certifications` mezcla filas viejas y nuevas del mismo `suite_hash`, y con `mean_exec is None` deja certificar como antes (`ai_os_core.py`, `verdict_for`) | Media | Nota en el informe de comparación cuando una de las tiradas es < 0.5.0. En Core, agregar solo tiradas con `execution_success_rate` (o ≥ 0.5.0) | Comparar dos tiradas 0.4.7 con fallos → aviso; certificación sin filas viejas |
| R-6 | **Pruebas más débiles de lo que dice la tabla.** `test_h12` solo mide que no se bloquee, no la pregunta «¿lanzar igualmente?». `test_h03` (GUI) hace `cancelar.set()` y no ejecuta `_al_cerrar`/`_esperar_y_cerrar`. `test_h16` no comprueba ni la confirmación ni que «Consultar catálogo» ya no revalide. Ninguna prueba cancela en el sondeo dentro de una tirada (por eso R-1 pasó). H-18 «orden por gravedad» y H-25 solo con capturas | Baja | Añadir esas aserciones | Pruebas nuevas en verde |
| R-7 | **Detalles de reanudar.** (a) `_hechos` da por terminado cualquier caso con una fila `is_not_applicable=1`, incluida «ninguna aserción aplicable» o un `mr:*` no aplicable de un caso cancelado a mitad: ese caso no se completa. (b) Borra invocaciones ya pagadas de los casos a medias (`DELETE FROM invocation …`), contra «la salida cruda se guarda siempre», y lo hace sin transacción. (c) Las notas de fallos del manifiesto se duplican al reanudar | Baja | (a) Exigir también la fila de ejecución completa. (b) Conservar las filas marcadas como descartadas, dentro de una transacción. (c) Rehacer las notas | Prueba de reanudar con un caso semántico sin embeddings cortado a mitad |
| R-8 | **H-27 y B-5.** H-27: correcto como no corregible; señalar la CLI como vía accesible es razonable. B-5: el fallo de Nimble es del Broker/LARM, pero Model_Drift sí podría hacer dos cosas: (1) enviar a System 1 entradas más cortas (con 1 955 caracteres Laya rechaza por tamaño, y en `13_*` acepta pares pequeños); (2) avisar en el informe y en la ventana cuando el 100 % de los pares cayó a fallback («System 1 no aportó: N/N fallback»), en vez de dejarlo en las métricas. Además, `13_*` refleja llamadas reales a `/system1/judge`: conviene que conste su autorización | Baja | (1) recortar el payload; (2) aviso visible | Repetir X05: con payload recortado Laya responde, o el informe muestra el aviso de fallback total |

## Valoración
Las correcciones son amplias y en general sólidas, y la suite está verde. Hay una regresión nueva de peso: **R-1**. Pulsar «Cancelar» (o cerrar la ventana) durante una invocación se registra como fallo de ejecución del modelo. Eso puede dejar la tirada en `failed` sin poder reanudarla, o hacer que la comparación salga **bloqueada** sin motivo. Es el camino que tomarán casi todas las cancelaciones reales. R-2 y R-3 son defectos nuevos de reanudar con efectos externos (Core y coste). Recomiendo corregir R-1 a R-3 antes de dar 0.5.0 por buena.
