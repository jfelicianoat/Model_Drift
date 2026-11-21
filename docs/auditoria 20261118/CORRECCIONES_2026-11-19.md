# Correcciones de la auditoría 18-nov — Model_Drift 0.5.0 (19-nov-2026)

Cada hallazgo de `INFORME_AUDITORIA_2026-11-18.md`, qué se cambió y qué lo comprueba. Sin commits.

**Verificación final (tras dos revisiones independientes):** 463 pruebas propias en verde (antes 404), cobertura 92,9 % (umbral 92), `ruff` y
`mypy` limpios. Regresión de la auditoría en `tests/test_auditoria_2026_11_18.py` (39), modo accesible en `tests/test_accesible.py` (4) y pruebas nuevas de
la ventana en `tests/test_gui.py` y de la CLI en `tests/test_cli_integration.py`. Arnés de la ventana real
sobre 0.5.0: 7/7 (`evidencias/gui_v050_salida.txt`, capturas en `evidencias/gui_v050/`); cierre con tirada
en marcha: 9 invocaciones guardadas, 0 contadas como fallo y tirada `aborted`
(`evidencias/gui_v050_cerrar/G09_resultado.txt`). Pruebas de auditoría originales: 23/23 (T23 se actualizó
a la regla de Core decidida por el propietario, ver H-21).

| Hallazgo | Corrección | Comprobación |
|---|---|---|
| H-01 | Métrica `execution_success_rate` por caso; `fallo_nuevo` cuando la candidata no produce ninguna salida; `block_on_new_failures` (por defecto) bloquea | T05, T15, `test_h01_la_relacion…`, G06 |
| H-02 | Latencia/coste/tokens solo de invocaciones con salida | T06, T15, G06 |
| H-03 | Guardado incremental (`running` → `interrupted`), `mark_stale_runs`, cierre ordenado de la ventana | T09, `test_h03_*`, G09 |
| H-04 | El 422 debe nombrar la bandera y `/capabilities` no haberla anunciado; si se pierde a mitad, la tirada se para | T01 |
| H-05 | `split("/", 2)`; errores de «Lanzar» en diálogo | T13, `test_h05_*`, G03 |
| H-06/H-07 | Relaciones evaluadas por repetición por el camino común de invocación (cuenta, guarda con `variant_id`, presupuesto, cancelación) | T02, T03, T04 |
| H-08 | Evidencia por métrica; `output_match` solo con juez calibrado o etiqueta humana `correcta` | T07 |
| H-09 | `requested_params` distintos → no comparables | T10 |
| H-10 | Turnos previos y `context.documents` en el prompt | T11 |
| H-11 | «No aplica» fuera de la proporción de indeterminados (mejora C-9 adoptada) | T16 |
| H-12 | Sondeo del Broker en segundo plano y pregunta si no contesta | `test_h12_*`, G08 (0,0 s) |
| H-13 | `seed_status` solo de invocaciones con salida | T17 |
| H-14 | 5 repeticiones por defecto y aviso en la CLI | T12 |
| H-15 | Fuera el campo de política de «Ejecutar» y `ejecutar --politica` | inspección; pruebas de GUI |
| H-16 | «Consultar catálogo» solo consulta; botón «Revalidar» en «Probar System 1» con confirmación y cancelación | `test_h16_*` |
| H-17/B-1 | Cancelación dentro del sondeo y `DELETE /api/v1/tasks/{id}` al cancelar o agotar el plazo | `test_h17_*` |
| H-18 | Orden por gravedad, «—» sin cambio, «no aplica» rotulado, color propio de fallos, filtro «solo cambios», desglose en el resumen | `test_h18_*`, captura `gui_v050/11` |
| H-19/B-2 | `comparar` carga la suite del manifiesto y exige el mismo hash (CLI y ventana) | T08 y pruebas de CLI |
| H-20 | README actualizado (estructura, 0.5.0, accesibilidad, Core, B-5); mensajes de tratamientos externos en español | revisión del README |
| H-21 | Regla decidida: Core implícito documentado, visible en la barra de estado y con `core_enabled: false` / `MODEL_DRIFT_CORE_DISABLED=1` | `test_t23_core_implicito_se_puede_apagar` |
| H-22 | Juez conectado a `comparar`: juzga los cambios en los dos órdenes, guarda en `judgement`, da dirección solo calibrado; comando `calibrar-juez` | `test_h22_*`, `test_calibrar_juez_*` |
| H-23 | `embedding_model` llega al motor; caso sin aserción aplicable → «no aplica» con motivo; aviso previo | T21 |
| H-24 | Certificación cuenta los casos sin salida como no superados, exige ≥ 80 % de ejecución y agrega por `suite_hash` | T22 |
| H-25 | Barra de estado antes del Notebook, tablas con barras horizontal/vertical, textos que se ajustan | capturas `gui_v050` |
| H-26 | Tirada sin invocaciones = `failed`; `running` no se compara | `test_h26_*` |
| H-27 | Tk 8.6 no publica controles a UI Automation; se añade el **modo de texto accesible** `model-drift interactivo` (menús numerados, tiradas por número, confirmación con estimación, Ctrl+C vuelve al menú) y avisos en los dos `.bat` | `tests/test_accesible.py` (4) |
| B-5 | Diagnóstico: Nimble responde `MODEL_CAPABILITY_MISMATCH` a todo juicio (también con `target`) y Laya rechaza por tamaño. Es del Broker/LARM del PC IA; documentado con la acción para el operador | `evidencias/13_system1_metricas_broker.txt` |
| B-6 | El error de métricas dice qué claves sobran o faltan | `test_b6_*` |
| D-1…D-12 | Incluidas arriba; atajos Ctrl+Intro / Esc / F5; texto de token según Core; detalle de tirada en palabras | pruebas de GUI |
| E-1 | `model-drift reanudar <run_id>` y botón «Reanudar» en Tiradas: solo mide lo que faltaba y exige misma suite, instrumentos y parámetros | `test_e1_*` |
| E-2 | La ventana estima las invocaciones antes de lanzar | registro de la ventana |

**Fuera de Model_Drift (no se puede arreglar desde aquí):** B-5 necesita revisar en el PC IA por qué la
variante Nimble no anuncia la capacidad `decision` en el Broker/LARM.

## Revisión independiente de las correcciones (19-nov) y respuesta

El árbitro revisó el diff y las pruebas (`evidencias/revision_correcciones.md`). Todas sus objeciones se
aceptaron y se corrigieron:

| Obj. | Problema | Corrección | Comprobación |
|---|---|---|---|
| R-1 (alta) | Cancelar durante la espera del Broker contaba la invocación como fallo: tirada `failed` o comparación «Bloqueado» | `CANCELLED` no cuenta, no se guarda y deja la tirada cancelada | `test_r1_*`, G09 (0 fallidas) |
| R-2 | Reanudar no pedía permiso a Core y reenviaba `accepted` | `authorize_run` al reanudar; sin recibo `accepted` | `test_r2_*` |
| R-3 | Reanudar perdía el presupuesto | `budget_usd` en el manifiesto; CLI y ventana lo usan | `test_reanudar_respeta_el_presupuesto_original` |
| R-4 | Con 0 casos medibles no había veredicto honesto | `indeterminado` con motivo; nota si los «no aplica» superan a los medibles | `test_r4_*` |
| R-5 | Tiradas anteriores a 0.5.0 arrastraban los defectos | Aviso al compararlas; la certificación solo usa tiradas 0.5.0+ | `test_r5_*` |
| R-6 | Pruebas más débiles que lo afirmado | Pruebas de la pregunta «¿lanzar igualmente?», de que el catálogo no revalida y revalidar confirma, del orden de la tabla y del cierre ordenado | `test_r6_*` (4) |
| R-7 | Reanudar: caso a medias con «no aplica» se daba por hecho; borrado sin transacción; notas duplicadas | Criterio por caso, borrado en una transacción, notas de cierre limpiadas | `test_r7_*` |
| R-8 | System 1: carga grande y fallback silencioso | Entrada compacta (sin campos vacíos) y aviso «System 1 no aportó ningún juicio» | `test_r8_*` |

La evidencia `13_system1_metricas_broker.txt` incluye cinco juicios reales a System 1 del Broker hechos el
19-nov dentro de la autorización del usuario para pruebas reales de System 1 (18-nov, ~21:25).

**No corregible desde Model_Drift, con la decisión documentada:** H-27 (Tk 8.6 no publica controles a UI
Automation; la CLI es la vía accesible; cambiar de tecnología de interfaz es decisión del propietario) y B-5
(Nimble responde `MODEL_CAPABILITY_MISMATCH` en el Broker/LARM del PC IA, cuyo código no está en este equipo;
Model_Drift ya lo trata como fallback, lo avisa en el resumen y envía la entrada mínima).

## Revisión final (19-nov) y respuesta

El árbitro revisó la versión definitiva (`evidencias/revision_final.md`): R-1…R-8 resueltas sin defectos
nuevos y el modo `interactivo` probado con una sesión de 37 respuestas. Cinco detalles menores, todos
corregidos:

| Obj. | Problema | Corrección | Comprobación |
|---|---|---|---|
| F-1 | Una tirada cortada por presupuesto no podía terminarse | `reanudar --presupuesto` y, en la ventana, el campo «Presupuesto» si se rellena | `test_f1_*` |
| F-2 | Modo interactivo: identificadores tecleados, sin estimación de coste, error en inglés, confirmación antes de comprobar | Tiradas por número, estimación de invocaciones en la confirmación, validación en español, solo se ofrecen tiradas reanudables | `tests/test_accesible.py` |
| F-3 | Reanudar desde ventana/interactivo cargaba relaciones que la tirada no usó | `relaciones_para_reanudar`: solo si el manifiesto tiene instrumentos `mr:` | `test_f3_*` |
| F-4 | Parar una tirada en interactivo cerraba el programa y no estaba documentado | Ctrl+C durante una acción vuelve al menú; README lo explica | `test_ctrl_c_durante_una_accion_vuelve_al_menu` |
| F-5 | Cifras desfasadas en este documento | Actualizadas | — |

**B-5** sigue fuera del alcance de Model_Drift: el arreglo está en el Broker/LARM del PC IA. Diagnóstico
y pasos para el operador en `B-5_diagnostico_para_el_PC_IA.md`.
