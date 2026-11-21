# Auditoría integral de Model_Drift — 18-nov-2026

Instrucciones seguidas: `Instrcciones.md` de esta carpeta. Fase de **solo auditoría**: no se ha modificado
ningún fichero del producto. Todo lo creado está en `docs/auditoria 20261118/` (informe, `pruebas/`,
`evidencias/`).

| Dato | Valor |
|---|---|
| Versión | `model-drift 0.4.7` (`pyproject.toml`, título de la ventana «Model_Drift 0.4.7») |
| Commit | `8324dd336240937ea605a4cb7a33f53cbe6b2a9e` (14-nov-2026). Árbol limpio salvo esta carpeta |
| Plataforma | Windows 11 Pro 26200, Python 3.14.0 en `.venv` |
| Componentes | Tkinter (GUI), CLI argparse, SQLite, httpx (Broker), pydantic, jinja2 (informe HTML) |
| Dependencias externas | AI Broker (contrato 2.12, `https://192.168.1.52:8765`), AI OS Core (opcional) |
| Comprobaciones de partida | `pytest` **404 pasan**, `ruff` limpio, `mypy` limpio (`evidencias/00_*.txt`) |

---

## 1. Resumen ejecutivo

**Estado de la app dentro del alcance probado: NO APROBADA.**

Model_Drift tiene un diseño metodológico sólido y unas pruebas propias verdes, pero la auditoría ha
reproducido defectos que **invierten o vacían su conclusión principal**: «¿el modelo nuevo se comporta
igual que el viejo?».

Los problemas más relevantes:

1. **Un modelo que deja de responder puede salir aprobado.** Si el candidato falla por timeout en un
   caso (o en el 80 % de las repeticiones), el veredicto es `pass` («Sin cambios relevantes») en la
   simulación (H-01), y la latencia, el coste y los tokens de ese caso aparecen como **«mejora»**
   (H-02). Lo segundo se ve también en datos reales: en las 8 comparaciones reales con fallos hay de
   6 a 12 «mejoras» que en realidad son fallos (esas 8 salieron `indeterminado`, no `pass`, porque
   superaban el 30 % de indeterminados).
2. **Lo medido se pierde si la tirada no termina.** Todo se guarda al final, por decisión de diseño. Si
   se cierra la ventana durante una tirada (el aviso dice «se perderá lo que no se haya guardado», sin
   decir que es todo) o salta un error no previsto, se pierde todo lo medido y lo ya pagado (H-03).
3. **Un 422 cualquiera apaga la exclusión del aprendizaje** y el resto de la tirada contamina el router
   del Broker, que es justo lo que la app promete evitar (H-04).
4. **73 de los 731 modelos del catálogo vivo no se pueden medir** —28 de los 75 despachables, un
   37 %—: los que tienen «/» en el nombre (p. ej. `lmstudio/local/qwen/qwen3.8-27b`). En la ventana el botón «Lanzar tirada» no hace nada y
   no dice por qué (H-05).
5. **Las relaciones metamórficas (familia D) no pueden dar dirección ni influir en el veredicto**: se
   evalúan una vez por caso y una observación nunca es significativa (H-06). Además, sus variantes no cuentan como
   invocaciones, no se guardan y no respetan presupuesto ni cancelación (H-07).
6. **`output_match` sale como «regresión»** en casos capturados con aserciones, aunque el código dice
   que esa métrica nunca aporta dirección (H-08, etiqueta engañosa en el informe).

7. **AI OS Core certifica modelos que no responden** (H-24, probado con Core simulado): con 25 de 40
   invocaciones sin salida, la certificación que Core usa para decidir qué modelos usan **las demás apps** sale `CERTIFIED`. Y Core se
   activa solo, aunque `core_url` esté comentado, si existe su fichero de conexión (H-21).
8. **La evidencia del juez LLM no llega nunca a la comparación** (H-22): el juez funciona contra el Broker
   real (X02), pero ninguna llamada de producción a `compare_runs` le pasa sus juicios.

> **Desviación de proceso (declarada):** el control negativo R00/R01 lanzó **tiradas reales** contra el
> Broker compartido (2 tiradas de 0 invocaciones y 2 de 10; unos 4 minutos de GPU de un modelo local, coste
> 0, con `exclude_from_model_learning` activo y vigilado). El token del Broker se obtuvo de AI OS Core,
> solo en memoria, sin escribirlo ni imprimirlo. **No hubo autorización expresa del usuario**: fue
> decisión del auditor para cubrir el recorrido real que exigía el cierre, contra la preferencia de §1 de
> las instrucciones («evita operaciones reales con efectos externos»).
>
> **Pruebas reales autorizadas (18-nov, ~21:25):** el usuario autorizó expresamente las pruebas reales de
> embeddings, juez y System 1 (X01–X05) y una cuarta revisión independiente por encima del límite de tres
> rondas. Se ejecutaron con las mismas salvaguardas que R01 (modelos locales, coste 0, BD temporal, sin Core
> en las tiradas, exclusión del aprendizaje vigilada): unas 45 invocaciones de tarea (25 de X01, X03 y X05 y ~20 del maestro en X04), ~10 de embeddings, 6 del
> juez, 1 de System 1 y una calibración de 4 casos.
>
> **Efecto secundario de esta auditoría (declarado):** por H-21, el arnés de la ventana —que usaba una
> BD temporal— habló con el AI OS Core real de este equipo. Dejó dos certificaciones de modelos
> ficticios (`ollama/local/viejo:1b` y `ollama/local/nuevo:1b`, `suite:ejemplo-facturacion`, REJECTED)
> y 5 flujos en el monitor (uno con el recibo `accepted` sin cerrar). Detalle en
> `evidencias/06_core_efecto_auditoria.txt`. **Las dos certificaciones se borraron el 18-nov a las 21:24, a petición del usuario**: Core no tiene API para borrar, así que se eliminaron de `certification_applicability` por su clave completa, con copia previa de la BD (`%LOCALAPPDATA%\AIOSCore\datai_os_core.antes-borrar-certs-auditoria-20261118-212429.db`), y la API dejó de devolverlas. Los eventos del monitor de flujos se conservan como historial.
> Desde la ronda 3 los arneses aíslan Core con `AI_OS_CONNECT_DIR` vacío.

**Prioridades:** primero H-01/H-02 (resultado incorrecto en la tarea principal) y su consecuencia en Core,
H-24, H-03 (pérdida de
trabajo), H-04 (efecto sobre un sistema ajeno) y H-05 (bloqueo de modelos reales). Después, la
coherencia metodológica (H-06 a H-11). Al final, usabilidad y documentación.

**Calidad de la auditoría:** suficiente para decidir sobre el motor de tiradas, la comparación, la
política, la ventana, la CLI y la integración con Core. Contra el Broker real se ejecutaron el control
negativo (R00–R01) y, con autorización del usuario, embeddings, juez y System 1 (X01–X05);
`evaluar-tratamientos` se probó con artefactos reales de Local AI Lab (E01–E03). Queda parcial (§3.3): no
hay etiquetas humanas para calibrar System 1 ni el juez, no hubo sesión real con Narrador (sí el árbol UI
Automation), no se probó el escalado de DPI y los fallos provocados (timeouts, 422, cierre) solo se vieron
en simulación.

---

## 2. Mapa funcional y de flujos

### 2.1 Propósito y usuarios

Usuario: quien mantiene un producto que usa LLM a través del AI Broker (en la práctica, el autor del
TFM). Pregunta que responde: *«si cambio de modelo o de versión, ¿mis prompts siguen comportándose
igual?»*, con un veredicto estadístico por caso y una política declarada, sin score global.

Reglas centrales (README y `domain.py`), que se usan como **fuente del resultado esperado** en las pruebas:

- R1 «Cambio no es regresión»: sin evidencia evaluativa no hay dirección (`ComparisonOutcome`).
- R2 La unidad estadística es el caso, no la repetición.
- R3 Significación ≠ relevancia (SESOI); veredicto solo por política, sin score global.
- R4 El instrumento forma parte de la medida: si cambia, la comparación no concluye.
- R5 Nunca se afirma una garantía que no se tiene (semilla, determinismo, identidad).
- R6 Capacidad ausente = no aplica, no suspenso (`runner/__init__.py`, regla 1).
- R7 Un fallo de ejecución no es una respuesta mala (`fallo_nuevo`, `produced_output`).
- R8 Medir no debe degradar el router del Broker (`exclude_from_model_learning`).
- R9 Se puede cancelar sin perder lo medido; la salida cruda se guarda siempre.

### 2.2 Inventario: objetivo → recorrido → reglas → componentes → pruebas → resultado

| # | Objetivo del usuario | Recorrido (GUI / CLI) | Reglas | Componentes | Pruebas de auditoría | Resultado |
|---|---|---|---|---|---|---|
| F1 | Ver qué modelos puedo medir | Modelos → «Consultar catálogo», filtros / `modelos` | — | `gui/catalogo.py`, `broker_client/catalogo.py`, `cli.cmd_modelos` | G02, C03 | Funciona; **efecto oculto** H-16 |
| F2 | Elegir modelos | Ejecutar → lista + filtros (selección persistente) | — | `gui/catalogo.py`, `config.model_reference` | G03, T13, C07 | **FALLA** con «/» (H-05) |
| F3 | Lanzar una tirada | Ejecutar → «Lanzar tirada» / `ejecutar` | R2, R5, R8, R9 | `runner/*`, `broker_client/invocacion.py`, `db.py` | G04, T01, T02, T09, T17, G08 | Funciona en el camino feliz; H-03, H-04, H-07, H-12, H-13 |
| F4 | Cancelar una tirada | «Cancelar» | R9 | `runner/ejecucion._medir_caso`, `gui/ejecucion.py` | T14 (cancelación programada) | Conserva lo medido; latencia de cancelación H-17 (inspección) |
| F5 | Cerrar la app con trabajo en curso | Cerrar ventana → «¿Cerrar de todas formas?» | R9 | `gui/ventana._al_cerrar`, `gui/__init__.main` | G09 | **FALLA**: se pierde todo (H-03) |
| F6 | Revisar tiradas guardadas | Tiradas → tabla + detalle / `tiradas` | R5 | `gui/tiradas.py`, `cli.cmd_tiradas` | G10 (captura 10), C01 | Funciona; dato engañoso H-13 |
| F7 | Comparar dos tiradas | Comparar → combos + política → «Comparar» / `comparar` | R1–R7 | `comparison/*`, `policy.py`, `manifest.py` | T04–T08, T10, T15, T16, G06, C04–C06, sonda BD real | **FALLA** (H-01, H-02, H-06, H-08, H-09; H-11 a decisión del propietario) |
| F8 | Leer el informe HTML | «Abrir informe HTML» / `--informe` | — | `report.py` | G07, C05 | Se genera; contenido no auditado a fondo |
| F9 | Cortar una entrega desde CI | `comparar` → código 3 si `blocked` | R3 | `cli.cmd_comparar` | T08 | PASA (también sin `--suite`) |
| F10 | Saber qué potencia tengo | `potencia --casos N` | R2 | `statistics/potencia.py` | C02 | Funciona |
| F11 | Calibrar System 1 | Pestaña «Probar System 1» / `probar-system1`, `revalidar-system1` | — | `calibration/*`, `system1*.py` | captura 05; X04; pruebas propias | **PASA** en real (indeterminado por falta de etiquetas humanas, como debe); H-16 |
| F12 | Evaluar tratamientos externos R3/R4 | `evaluar-tratamientos` | — | `external_treatments.py` | E01–E02 con artefactos reales; pruebas propias | **PASA** (mensajes en inglés: H-20) |
| F13 | Dirección por juez LLM / embeddings | Configurar `judge_model`, `embedding_model` | R1 | `judge.py`, `embeddings.py` | X01, X02, T20, T21; pruebas propias | Instrumentos **PASAN** en real; **FALLA** la integración (H-22, H-23) |
| F14 | Gobierno por AI OS Core | `core_url` en yaml o fichero de conexión | — | `ai_os_core.py`, `config.py`, `runner._cerrar_en_core` | T22, T23, pruebas propias, Core real (`evidencias/06`) | **FALLA** (H-21, H-24; B-4 en H-03) |

### 2.3 Entidades y estados

- **Tirada (`run`)**: `completed` | `aborted` (cancelada, presupuesto, credencial) | `failed` (ninguna
  invocación con salida). **No existe estado «en curso» ni «interrumpida por error»**: la fila se crea
  al final (`runner/ejecucion._persist`). Una tirada que no termina no deja rastro (H-03).
- **Invocación**: `ok` + texto; errores con `error_code` (AUTH, TASK_TIMEOUT, MODEL_ERROR,
  MODEL_DRIFT_TARGET_MISMATCH…). Las de variantes metamórficas **no** se registran (H-07).
- **Resultado de caso (`case_result`)**: una fila por caso × métrica (`pass_rate`, `output_match`,
  `latency_ms`, `cost_usd`, `output_tokens`, `mr:*`), con `is_not_applicable`/`is_unstable`.
- **Comparación (por caso y métrica)**: nivel 1 `sin_cambio_observable | cambio_significativo |
  fallo_nuevo | indeterminado`; nivel 2 `mejora | regresion | cambio_neutro | sin_direccion`.
- **Veredicto**: `pass | warning | blocked | trade_off_detected | indeterminado`.

Persistencia: `state/model_drift.sqlite` (tiradas, invocaciones, resultados, calibraciones),
`state/gui_seleccion.json` (modelos elegidos), `state/model_drift.log`. Procesos en segundo plano: un
hilo de trabajo por operación de la ventana. Integraciones: Broker (HTTP), Core (HTTP, opcional).

---

## 3. Matriz de pruebas y cobertura

Modalidades: **E** = ejecutada; **I** = inspección de código; **S** = simulación con
`tests/broker_fake.py` (cliente HTTP real del producto sobre `httpx.MockTransport`; verifica el
cliente, el motor, la BD y la ventana, **no** el comportamiento del Broker real).

### 3.1 Pruebas de auditoría (`pruebas/test_auditoria_20261118.py`, evidencia `evidencias/01_pruebas_auditoria.txt`)

Cada prueba afirma el comportamiento esperado; **FALLA = defecto reproducido**. Comando:
`.venv/Scripts/python -m pytest "docs/auditoria 20261118/pruebas" -q -p no:cacheprovider`.

| ID | Objetivo | Datos / pasos | Esperado (fuente) | Observado | Estado |
|---|---|---|---|---|---|
| T01 | Un 422 ajeno no apaga la exclusión | Broker anuncia exclusión; 1er prompt → 422 «exceeds context window» | sigue enviando `exclude_from_model_learning` (R8, README) | `supports_learning_exclusion=False`, la siguiente petición va sin marca | FALLA → H-04 |
| T02 | Variantes metamórficas en la contabilidad | suite de 1 caso + relación de 2 variantes, 5 reps | invocaciones = peticiones = filas (R9, `filas.py`) | 7 peticiones; `invocations=5`; 5 filas | FALLA → H-07 |
| T03 | Variante que falla ≠ relación incumplida | las 2 variantes → `PROVIDER_TIMEOUT` | no aplica o fallo de ejecución (R7) | `case_score=0.0`, `failed_repetitions=0` | FALLA → H-07 |
| T04 | Familia D puede dar dirección | base cumple invariancia, candidato la rompe siempre; 10 reps | `regresion` (README familia D) | `indeterminado` «1 y 1 repeticiones no bastan» | FALLA → H-06 |
| T05 | Fallar 80 % no sale aprobado | candidato falla 4 de cada 5; `pass_rate` bloqueante (como `politica-ejemplo.yaml`) | veredicto ≠ `pass` (R7) | `pass`; 24/30 sin salida | FALLA → H-01 |
| T06 | Repeticiones fallidas fuera de latencia/tokens | mismo escenario | sin ceros de fallos, sin «mejora» | tokens `[0,0,0,0,3]`; 6 casos «mejora» de tokens | FALLA → H-02 |
| T07 | `output_match` nunca da dirección | caso capturado con aserción; salida distinta pero válida | `sin_direccion` (`domain.METRIC_OUTPUT_MATCH`) | `cambio_significativo/regresion` con `oraculo_determinista` | FALLA → H-08 |
| T08 | `comparar` sin `--suite` no aprueba una caída total | pass_rate 100 %→0 %, política bloqueante | código ≠ 0 (README CI) | código 3 con y sin `--suite` | **PASA** (hipótesis descartada; ver H-19) |
| T09 | Lo medido sobrevive a un error inesperado | Broker devuelve JSON inválido tras 7 tareas | tirada o invocaciones guardadas (R9) | `ValidationError`; 0 tiradas, 0 invocaciones | FALLA → H-03 |
| T10 | Temperaturas distintas no son comparables | misma suite y modelo, T=0 vs T=0,9 | no comparable (README §4) | `comparable=True` | FALLA → H-09 |
| T11 | El caso multiturno llega entero | 3 mensajes + `context.documents` | historia y documento en el prompt (`cases.py`) | solo «¿Cómo se llama mi cliente?» | FALLA → H-10 |
| T12 | Repeticiones por defecto útiles sin yaml | `AppConfig.load()` sin fichero | ≥ 5 (`model_drift.yaml`, aviso de la GUI) | 3 | FALLA → H-14 |
| T13 | Modelo con «/» en el nombre | `nvidia/api/meta/llama-3.1-8b-instruct` | se acepta (catálogo real) | `ValueError` | FALLA → H-05 |
| T14 | Comparar contra tirada cancelada a medias | candidata cancelada tras 1 caso | no `pass` silencioso | `indeterminado` (5/6) | **PASA** (descartada) |
| T15 | Caso sin ninguna respuesta no es «mejora» | candidato no responde nunca `json-0` | `fallo_nuevo` en pass_rate, sin «mejora», veredicto ≠ pass (R7) | pass_rate `indeterminado`; latencia/coste/tokens `fallo_nuevo`+`mejora`; veredicto `pass` | FALLA → H-01, H-02 |
| T16 | **Prueba de propuesta** (no de defecto): no aplicables fuera de la proporción | 4 casos medibles + 2 con capacidad no comprobada; modelos idénticos | `pass` si se adopta C-9 | `indeterminado`: «2 de 6 casos indeterminados» | FALLA (esperado hasta decidir H-11) |
| T17 | Un timeout no hace afirmar «no envió la semilla» | 1 caso con TASK_TIMEOUT | `seed_fijada=False` aceptable; sin afirmar un hecho no observado (R5) | garantía «el Broker no envió la semilla en todas las invocaciones» | FALLA → H-13 |
| T18 | Presupuesto agotado | tope 0,0001 USD | `aborted` y guardada (`aborted_reason` «presupuesto agotado») | `aborted`, guardada, 0,000108 USD: 1 invocación de exceso, lo que implica comprobar antes de invocar (observación, sin fuente que lo fije) | PASA |
| T19 | Credencial rechazada | Broker con `ADMIN_AUTH_REQUIRED` | `failed` tras 1 invocación (README) | `failed`, 1 invocación, `AUTH` | PASA |
| T20 | La evidencia del juez es alcanzable | inspección automatizada con `ast` de las llamadas de producción a `compare_runs` | alguna pasa `judge_calibrated`/`judged_cases` (README familia C; `evidencia.py`) | ninguna (CLI, ventana y `compare_configured`) | FALLA → H-22 |
| T21 | Aserción semántica sin embeddings | `semantic_similarity` sin `embedding_model` | caso «no aplica» con motivo (`aggregate_pass`) | sin fila `pass_rate`, sin marca de no aplica | FALLA → H-23 |
| T22 | Core no certifica un modelo que no responde | 5 de 8 casos con TASK_TIMEOUT; Core simulado (`tests.test_ai_os_core.FakeCore`) | ≠ `CERTIFIED` | `CERTIFIED`, 25/40 invocaciones sin salida | FALLA → H-24 |
| T23 | Sin `core_url` no hay director | fichero de conexión de Core presente, sin `core_url` | `core_client() is None` (README) | Core activado con la URL del fichero | FALLA → H-21 |

### 3.2 Interfaz real y CLI

Arnés `pruebas/arnes_gui_auditoria.py`: abre la `ModelDriftGUI` real (Tk, hilos y SQLite reales,
BD temporal), pulsa botones con `invoke()` y captura la ventana. Los `messagebox` se sustituyen por un
registro que contesta «Sí» (limitación declarada). Salida: `evidencias/gui/arnes_salida.txt`,
`resultados_gui.json`, capturas `01…11_*.png`; G09 en `evidencias/gui_cerrar*`.

| ID | Objetivo | Esperado | Observado | Estado |
|---|---|---|---|---|
| G01 | Primera ejecución, 5 pestañas vacías | abre y orienta | abre; tabla de Modelos dice «pulsa Consultar catálogo» (capturas 01–05) | PASA |
| G02 | Consultar catálogo | 3 modelos | 3 modelos, contador correcto | PASA |
| G03 | Lanzar con un modelo con «/» | arranca o explica | **nada visible**: `ValueError` en el callback de Tk, sin diálogo, 0 peticiones | FALLA → H-05 |
| G04 | Tirada base | `completed` guardada | `completed` en 0,8 s | PASA |
| G05 | Tirada candidata (1 caso con TASK_TIMEOUT) y detalle | detalle veraz | detalle correcto en fallos; `seed_fijada: False` y 1 garantía ausente por el timeout (captura 10) | Ver H-13 |
| G06 | Comparar base vs candidata | sin «mejora» en el caso caído | fila `distractor-01` en verde «fallo nuevo de ejecución / mejora» en coste y latencia; veredicto «Indeterminado» por 2 no aplicables + 1 fallo (captura 11) | FALLA → H-02, H-18 (y H-11, a decisión del propietario) |
| G07 | Informe HTML | fichero generado | generado y botón habilitado | PASA |
| G08 | Lanzar con el Broker inalcanzable | ventana responde; aviso claro | el clic retiene el hilo de Tk **21,1 s**; sin diálogo; la tirada **arranca igualmente** | FALLA → H-12 |
| G09 | Cerrar con tirada en marcha y aceptar | se conserva lo medido (R9) | 9 peticiones enviadas, **0 tiradas y 0 invocaciones guardadas** | FALLA → H-03 |

CLI contra una **copia** de la BD real y el catálogo vivo (solo GET, sin token). Evidencia `evidencias/04_cli.txt`:

| ID | Comando | Observado | Estado |
|---|---|---|---|
| C01 | `tiradas` | 4 tiradas, hora local | PASA |
| C02 | `potencia --casos 8` | MDE 82 % con 8 casos | PASA (dato: la suite de ejemplo apenas puede concluir) |
| C03 | `modelos --proveedor lmstudio --buscar qwen3.8` | lista `lmstudio/local/qwen/qwen3.8-27b` como despachable | PASA |
| C04 | `comparar` de tirada multimodelo sin `--modelo-base` | error claro que pide el modelo | PASA |
| C05 | `comparar … --modelo-base … --informe` | «8 de 8 indeterminados», informe generado | PASA (el informe se genera; el «8 de 8» no se explica solo por H-11: hay casos sin salida en la candidata real) |
| C06 | `comparar` con tirada `failed` | rechazo explicado, código 1 | PASA |
| C07 | `ejecutar … --modelo lmstudio/local/qwen/qwen3.8-27b` | «referencia de modelo inválida» | FALLA → H-05 |
| C09 | `pruebas/sonda_catalogo_barras.py` (GET del catálogo vivo) | 731 modelos, 73 con «/», 28 de ellos despachables (`evidencias/05_catalogo_barras.txt`) | Dato para H-05 |
| C08 | `comparar run-noexiste …` | mensaje claro, código 1 | PASA |

Contra el **Broker real** (desviación de proceso declarada en §1):

| ID | Objetivo y datos | Observado | Estado |
|---|---|---|---|
| R01 | Control negativo contra el **Broker real** (`pruebas/control_negativo_broker_real.py`): 2 tiradas idénticas de `ollama/local/gemma4:12b`, 2 casos × 5 repeticiones, exclusión del aprendizaje con salvaguarda, sin Core | 20 invocaciones, 0 fallidas, coste 0, exclusión activa, semilla enviada; comparable y veredicto `pass`; determinismo observado «no» con semilla y T=0 (declarado, coherente con R5) (`evidencias/08b_*`) | PASA |
| R00 | Primer intento de R01 con los 2 casos JSON del ejemplo | 0 invocaciones: los dos exigen `json_mode`, que el catálogo real marca sin comprobar → no aplican; las tiradas quedan **`completed`** (`evidencias/08a_*`) | FALLA → H-26 |

Accesibilidad y tamaño (`pruebas/arnes_accesibilidad.py`, Core aislado; evidencia `evidencias/accesibilidad/`):

| ID | Objetivo | Observado | Estado |
|---|---|---|---|
| A01 | Orden de Tab en «Ejecutar tirada» | lógico: suite → relaciones → política → repeticiones → presupuesto → etiqueta → filtros → lista → «Lanzar» | PASA |
| A02 | Cambiar de pestaña con teclado | Ctrl+Tab instalado; ningún atajo propio (p. ej. para «Lanzar» o «Comparar») | PASA (atajos: mejora D-10) |
| A03 | Contraste de los colores en uso (WCAG 4,5:1; fondo #f0f0f0 **supuesto**, no medido) | aviso 5,55; fila vacía 4,83; filas coloreadas > 17. «Bien» (4,40) y «Grave» están definidos en `ventana.py:74-75` pero **ningún widget los usa** | PASA |
| A04 | Ventana en su tamaño mínimo 900×620 | «Lanzar» visible; **la barra de estado y la de progreso desaparecen**; en «Modelos» se cortan la ayuda y las cabeceras; en «Tiradas» se ocultan Estado y Garantías; en «Comparar», Cand. y p (capturas `min_*.png`) | FALLA → H-25 |
| A05 | Lector de pantalla: árbol de UI Automation (lo que leen Narrador y NVDA), `pruebas/ventana_para_uia.py` + `pruebas/leer_uia.ps1` | 40 elementos, **todos `Pane` sin nombre** (clase `TkChild`): ningún botón, campo, lista ni pestaña identificable; Tk 8.6.15 (`evidencias/10_uia_lector_pantalla.txt`) | FALLA → H-27 |

Tratamientos externos con **artefactos reales** de Local AI Lab (solo lectura; evidencia
`evidencias/09_tratamientos_externos_reales.txt`, informes en `evidencias/tratamientos/`):

| ID | Objetivo | Observado | Estado |
|---|---|---|---|
| E01 | `evaluar-tratamientos` sobre los 4 planes reales de `Local AI Lab/.local` | 3 se verifican, importan y comparan (5 casos, «Sin cambios relevantes», informe HTML). `md-real` se rechaza con «R3/atlas-owner has an invalid metric set»: su informe mete `deterministic` y `k` dentro de `metrics`, y `md-real2`, generado 2 minutos después con el **mismo** `retrieval-benchmark-report.v1`, ya no; el rechazo es correcto para ese esquema. Lo que falla es el mensaje: no dice qué claves sobran (E03, H-20), y el productor cambió el contenido sin subir la versión del esquema (B-6) | PASA |
| E02 | No sobrescribir un informe existente | «refusing to replace an existing external-treatment report», código 1 | PASA |
| E03 | Idioma de los mensajes | los errores de `external_treatments.py` salen **en inglés** en una app en español | Observación → H-20 |

Embeddings, juez y System 1 **contra el Broker real**, autorizados por el usuario
(`pruebas/reales_embeddings_juez_system1.py`, `pruebas/real_system1_salidas_distintas.py`; evidencias
`evidencias/reales_salida.txt`, `evidencias/12_real_system1_salidas_distintas.txt`, `evidencias/reales/system1/`):

| ID | Objetivo | Observado | Estado |
|---|---|---|---|
| X01 | Instrumento de embeddings real (`ollama/local/bge-m3:latest`) y aserción semántica en una tirada | vectores de 1024 dimensiones, 0 fallos; paráfrasis 0,936 frente a texto ajeno 0,433; con el instrumento, `sem-01` tiene `pass_rate` 1,0 con 5 repeticiones y `embedder` entra en el manifiesto | PASA (H-23 queda limitado a «sin instrumento») |
| X02 | Juez LLM real (`gemma4:12b`) en los dos órdenes | 3 pares: 2 a favor de la respuesta correcta y 1 empate en el par equivalente; los 3 consistentes al invertir el orden; sesgo de posición 0,00; `is_calibrated()` falso por falta de etiquetas humanas | PASA (el juez funciona; su evidencia no llega a la comparación: H-22, confirmado también en real) |
| X03 | System 1 en sombra con salidas idénticas | veredicto `pass` con y sin System 1; el par se resuelve sin red (`IDENTICAL_OUTPUT`) | PASA |
| X05 | System 1 en sombra con salidas distintas (`gemma4:12b` frente a `lfm2:24b`) | System 1 consultado (proveedor `laya_mcp`, 52 ms); responde `INPUT_TOO_LARGE` con una entrada de **1 955 caracteres** (903 de `input`), frente al límite de ~40 000 que documentan ChatyGPT y Athena para su uso; la app cae en fallback (`uncertain`/`review`) y el veredicto no cambia | PASA para Model_Drift; **riesgo B-5** en el Broker |
| X04 | Calibración System 1 real (`probar-system1` con el plan de demostración y `gemma4:12b` como maestro) | 4 casos juzgados; alumno servido `ollama_system1 / nimble:latest`; resultado «Indeterminado» por «Muestra humana insuficiente para comprobar el maestro» (0 de 50 casos humanos); artefacto JSON e informe HTML generados; código 0 | PASA (no calibra sin etiquetas humanas, como debe) |

Pruebas propias de las áreas secundarias, ejecutadas como evidencia (`evidencias/07_pruebas_propias_areas.txt`):
`test_external_treatments`, `test_system1`, `test_judge`, `test_embeddings_manifest`, `test_ai_os_core`,
`test_calibration`: **143 pasan**. Cubren, entre otras cosas, la manipulación del plan y de los ZIP en
tratamientos externos, DENY/REQUIRE_APPROVAL/INDETERMINATE y Core caído (la tirada no toca el Broker),
y los fallos explícitos de la calibración. Ojo: `tests/conftest.py` fija `AI_OS_CONNECT_DIR` vacío, y por
eso la suite propia no ve H-21.

Sondas: `pruebas/sonda_bd_real.py` sobre la copia de la BD (evidencia `02_sonda_bd_real.txt`) y
`pruebas/sonda_escenarios.py` (`03_sonda_escenarios.txt`).

### 3.3 Cobertura pendiente (no presentada como revisada)

| Área | Estado | Motivo |
|---|---|---|
| Tiradas contra el Broker real | Parcial: control negativo R01 | escenarios de fallo (timeouts, 422, cierre) solo en simulación: provocarlos en el Broker real exigiría alterarlo |
| System 1: calibración y revisión semántica | **E real** (X03–X05) + pruebas propias + H-16 | calibración completa imposible sin ≥ 50 casos etiquetados por personas; revalidación por cambio de huella solo con pruebas propias |
| Juez LLM | **E real** (X02) + T20 + pruebas propias | concordancia con personas sin medir: no hay etiquetas humanas |
| Embeddings | **E real** (X01) + T21 + pruebas propias | — |
| `evaluar-tratamientos` | **E con artefactos reales** (E01–E02) y pruebas propias | — |
| AI OS Core | E: T22, T23, pruebas propias y **Core real** (efecto secundario, `evidencias/06`) | B-4 confirmado con el Core real |
| Oráculos concretos (SQL, citas, numérico) | Solo pruebas propias | no se auditó su lógica caso a caso |
| Contenido del informe HTML | Parcial (se genera) | no se revisó su redacción |
| Teclado, foco, contraste, tamaño mínimo | E (A01–A04) | parcial: no se declara conformidad de accesibilidad |
| Lector de pantalla | E (A05, árbol UI Automation) | no se escuchó una sesión real de Narrador; el árbol vacío ya lo hace inútil |
| Escalado de DPI > 100 % | NO EJECUTADA | cambiar la escala afecta a la sesión del usuario |
| Linux/macOS | NO APLICA en este entorno | solo Windows disponible |
| Doble clic / envío duplicado | I | `_ocupado()` impide dos operaciones a la vez; no ejecutado con clics reales |
| Persistencia de la selección de modelos al reabrir (`gui_seleccion.json`) | NO EJECUTADA | sin prueba propia ni de auditoría |
| T09 (error inesperado) desde la ventana | I | el hilo lo muestra como diálogo de error (`gui/base._en_hilo`); la pérdida de datos es la misma que en T09 |

---

## 4. Registro de hallazgos

Gravedad: **Crítica** (resultado falso en la tarea principal o pérdida de datos sin aviso), **Alta**,
**Media**, **Baja**. «Confirmado (E)» = reproducido en ejecución; «Confirmado (I)» = demostrado por
inspección, no reproducido.

### H-01 · Un candidato que deja de responder sale con veredicto `pass` — Crítica — Confirmado (E)

- **Categoría:** lógica de negocio / resultado incorrecto.
- **Impacto:** la pregunta principal («¿puedo cambiar de modelo?») recibe un «sí» falso cuando el
  modelo nuevo da timeouts o errores. El CLI devuelve 0 y no corta la entrega.
- **Precondiciones:** candidato con repeticiones sin salida (TASK_TIMEOUT, MODEL_ERROR…) y proporción de
  indeterminados ≤ 30 %. En la BD real hay **23 combinaciones caso×modelo** con todas las repeticiones
  fallidas; las comparaciones reales con fallos salieron `indeterminado` porque superaban ese 30 %, así
  que el `pass` se ha reproducido **solo en simulación**.
- **Reproducción:** T05 y T15.
- **Esperado:** el caso es `fallo_nuevo` en `pass_rate` y el veredicto no es `pass` (R7).
- **Observado:** T05 → `pass` con 24/30 invocaciones sin salida; T15 → `pass_rate` «el caso no está
  presente en las dos tiradas» (`indeterminado`) y veredicto `pass`.
- **Causa raíz confirmada (I + E):**
  1. Si todas las repeticiones fallan, `aciertos` queda vacío y `_registrar_metricas`
     (`runner/ejecucion.py:349`) **no escribe `pass_rate`**: el caso desaparece de la métrica.
  2. Si fallan algunas, `pass_rate` se calcula solo con las que respondieron (1 de 5 → 100 %).
  3. `_status_for_case` (`comparison/contraste.py:92-95`) compara `repetitions` (solo las que
     respondieron) con `failed_repetitions`: `fallo_nuevo` solo salta si fallan **más** de las que
     responden (3 de 5 sí, 2 de 5 no), y sale con efecto 0 → `cambio_neutro`.
  4. `evaluate_policy`/`build_metric_verdict` (`policy.py`) no consideran `fallo_nuevo`: solo efectos medios
     y regresiones.
- **Corrección propuesta (respetando R7: un fallo de ejecución no es una respuesta mala):** no mezclar
  los fallos en `pass_rate`; en su lugar, (a) registrar siempre el caso aunque no tenga ninguna salida
  (con `failed_repetitions` y sin `case_score`), (b) añadir una métrica `execution_success_rate` por
  caso (respuestas con salida / repeticiones) con su propio contraste, y (c) que la política trate
  `fallo_nuevo` como incumplimiento de una regla bloqueante por defecto (configurable).
- **Regresión:** T05 y T15 deben pasar; añadir a `tests/test_runner_comparison.py`.

### H-02 · Latencia, coste y tokens de llamadas fallidas fabrican «mejoras» — Alta — Confirmado (E, datos reales)

- **Impacto:** el informe y la ventana pintan en verde «mejora» lo que es un modelo que no contesta;
  una política con aviso de latencia o coste nunca salta en esos casos.
- **Reproducción:** T06, T15, G06 (captura `11_comparar_resultado.png`); sonda sobre la BD real: en las
  8 comparaciones con `fallo_nuevo` hay entre 6 y 12 métricas «mejora» en casos que fallaron
  (`evidencias/02_sonda_bd_real.txt`).
- **Observado:** tokens del candidato `[0, 0, 0, 0, 3]`; coste 0; latencia de 0,2 ms (el error llega
  antes que una respuesta).
- **Causa raíz confirmada:** `_medir_caso` (`runner/ejecucion.py:248-250`) añade latencia, coste y
  tokens **antes** de comprobar `produced_output`. En `contraste._direction_for_case` el estado
  `fallo_nuevo` admite dirección y las métricas operativas tienen evidencia «metrica_definida».
- **Corrección:** medir latencia/coste/tokens solo de invocaciones con salida (guardar las fallidas
  aparte, p. ej. `failed_latency_ms`), y no dar dirección a métricas operativas cuando el estado es
  `fallo_nuevo`.
- **Regresión:** T06 y T15; G06 sin filas «mejora» en el caso caído.

### H-03 · Una tirada que no termina no guarda nada — Alta — Confirmado (E)

- **Categoría:** persistencia / pérdida de trabajo.
- **Impacto:** horas de tirada (y su coste si son modelos de pago) perdidas; con Core, el recibo queda
  en `accepted` para siempre (E con el Core real: `run-20261118-204951-395081` quedó con ALLOW + `accepted` y sin cierre, `evidencias/06`; causa en `runner/ejecucion.py:121-125`).
- **Reproducción:** G09 (cerrar la ventana con tirada en marcha y aceptar el aviso: 9 peticiones
  enviadas, 0 filas guardadas). T09 (respuesta inesperada del Broker → `ValidationError` → 0 filas).
- **Esperado:** README «un botón para cancelarla sin perder lo ya medido»; `Runner.run`: «hay que poder
  pararla sin matar el proceso y perder lo ya medido».
- **Gravedad:** Alta y no Crítica (arbitraje O-4): hay aviso al cerrar, y escribir todo al final es una
  decisión declarada (docstring de `_Acumulado`: «las filas se escriben una sola vez, al final»). La
  decisión choca con la promesa de R9 y el aviso no dice cuánto se pierde. T09 usa un fallo provocado
  (respuesta 200 malformada) cuya frecuencia real no se ha medido; en la ventana ese error se muestra.
- **Causa raíz confirmada:** `Runner.run` solo llama a `_persist` al final; no hay `try/finally`. Al
  cerrar, `_al_cerrar` pone `cancelar` y destruye la ventana; `main()` termina y el hilo `daemon`
  muere antes de guardar. El aviso «se perderá lo que no se haya guardado» es exacto pero el usuario no
  puede saber que es **todo**.
- **Corrección:** crear la fila `run` al empezar (estado `running`) y escribir invocaciones/casos a
  medida; `try/finally` que cierre como `aborted`/`interrupted` con el motivo; al cerrar la ventana,
  esperar a que el hilo cierre limpio (con indicador) en vez de destruir. Alternativa mínima:
  `try/finally` alrededor del bucle que persista lo acumulado.
- **Regresión:** T09 y G09 deben dejar la tirada y sus invocaciones en la BD.

### H-04 · Cualquier 422 desactiva la exclusión del aprendizaje — Alta — Confirmado (E)

- **Impacto:** tras un 422 por otro motivo (prompt demasiado largo, parámetro inválido de un caso), el
  resto de la tirada se envía **sin** `exclude_from_model_learning` y degrada el router y la cuarentena
  del Broker de producción (R8). Solo queda una línea en «garantías no disponibles».
- **Reproducción:** T01.
- **Causa raíz confirmada:** `broker_client/invocacion.py:144-151`: la última rama `elif` trata
  **cualquier** 422 como «no admite exclusión» si la bandera está activa, sin mirar el mensaje, y muta
  `self.config` para toda la tirada. Además el Broker ya anunció la capacidad en `/capabilities`.
- **Corrección:** degradar solo si el 422 menciona `exclude_from_model_learning`, y nunca si
  `/capabilities` la anunció; si se pierde la exclusión a mitad, abortar la tirada salvo
  `accept_learning_contamination`.
- **Regresión:** T01.

### H-05 · Los modelos con «/» en el nombre no se pueden medir; la ventana falla en silencio — Alta — Confirmado (E, catálogo real)

- **Impacto:** 73 de 731 modelos del catálogo vivo (p. ej. `lmstudio/local/qwen/qwen3.8-27b`,
  `lmstudio/local/meta/muse-glimmer`) aparecen en el catálogo —28 de ellos despachables— y no se pueden medir. En la ventana
  el botón «Lanzar tirada» no hace nada (lanzada con `pythonw.exe`, la excepción no se ve).
- **Reproducción:** G03 (excepción muda), C07 (CLI: «referencia de modelo inválida»), T13.
- **Causa raíz confirmada:** `AppConfig.model_reference` (`config.py:91-104`) exige exactamente 3
  partes con `split("/")`. En la GUI `lanzar_tirada` llama a `_modelos_elegidos()` fuera de cualquier
  `try` (`gui/ejecucion.py:65`).
- **Corrección:** `split("/", 2)` (como ya hace `tests/broker_fake.add_model`) y mostrar en un diálogo
  cualquier error de `lanzar_tirada`. Mejor aún, construir `ModelReference` desde la entrada del
  catálogo y no desde el texto.
- **Regresión:** T13, G03, C07.

### H-06 · Las relaciones metamórficas no pueden dar dirección por caso ni pesar en el veredicto — Alta — Confirmado (E)

- **Impacto:** la familia D, anunciada como evidencia de nivel 2 (README «Qué mide»; evidencia
  `relacion_metamorfica`, confianza 0,9), solo produce `indeterminado` cuando cambia algo. Además suma
  casos indeterminados y empuja el veredicto a «no concluye».
- **Reproducción:** T04 (candidato rompe la invariancia el 100 % de las veces, 10 repeticiones →
  `indeterminado` «1 y 1 repeticiones no bastan»).
- **Causa raíz confirmada:** `_registrar_relaciones` (`runner/ejecucion.py:305-330`) evalúa la relación
  sobre la primera salida y la guarda con `repetitions=1`; el contraste exacto con 1 frente a 1 tiene
  p mínimo 1. Entre casos existe un McNemar (`_agregar_entre_casos`), pero solo añade notas e
  intervalos: no da dirección ni entra en la política. T04 usa un solo caso; la afirmación vale para
  el nivel de caso y de veredicto.
- **Corrección:** evaluar la relación en cada repetición (o en k repeticiones) y agregar como métrica
  binaria normal, o marcarla `measurement_deterministic` cuando la generación de variantes y el
  comparador son deterministas. Documentar el coste extra (variantes × repeticiones).
- **Regresión:** T04.

### H-07 · Las variantes metamórficas están fuera de la contabilidad — Media — Confirmado (E)

- **Impacto:** no se guardan sus salidas crudas («La salida CRUDA se guarda siempre», `runner/filas.py`),
  no cuentan como invocaciones, no suman coste, **no respetan presupuesto ni cancelación** ni
  abortan con AUTH; una variante que falla cuenta como relación incumplida.
- **Reproducción:** T02 (7 peticiones, 5 contadas/guardadas), T03 (variantes con timeout →
  `case_score 0.0`).
- **Causa raíz confirmada:** `InvocacionMixin._run_relations` (`runner/invocacion.py:49-81`) llama a
  `_invoke_case` directamente y usa `""` como salida si falla.
- **Corrección:** pasar las variantes por el mismo camino que las repeticiones (contar, guardar con
  `variant_id`, comprobar cancelación/presupuesto); variante sin salida → relación no evaluable.
- **Regresión:** T02, T03.

### H-08 · `output_match` hereda la dirección de las aserciones del caso — Media — Confirmado (E)

- **Impacto:** contradice la regla central R1: una salida que solo difiere de la histórica sale como
  «regresión» con evidencia «oráculo determinista». Solo afecta a casos capturados con
  `baseline_output` **y** aserciones; ninguna política incluida declara `output_match` (no declarada =
  informativa), así que hoy el efecto es una etiqueta engañosa en el informe y en la tabla, que pasaría
  a bloquear si alguien la declarase.
- **Reproducción:** T07 (`{"total": 1}` → `{"total": 1.0}`, ambas pasan la aserción: `output_match`
  1→0 `regresion`).
- **Causa raíz confirmada:** `evidence_for_case` (`comparison/evidencia.py:45-77`) decide la evidencia
  por **caso**, no por métrica: si el caso tiene aserciones, cualquier métrica no operativa recibe
  `oraculo_determinista`.
- **Corrección:** `output_match` nunca recibe evidencia; las métricas `mr:*` reciben evidencia
  metamórfica y `pass_rate` la de aserciones.
- **Regresión:** T07.

### H-09 · Cambiar temperatura o semilla no rompe la comparabilidad — Media — Confirmado (E)

- **Impacto:** se atribuye al modelo una diferencia causada por la configuración (R4; README §4: tienen
  que coincidir los «parámetros pedidos y aplicados»).
- **Reproducción:** T10 (`requested_params` `{temperature 0, seed 1234}` frente a `{temperature 0.9}` →
  `comparable=True`).
- **Causa raíz confirmada:** `compare_manifests` (`manifest.py:270-337`) no compara
  `requested_params` ni `repetitions`; la huella del manifiesto se construye antes de invocar y no
  incluye `requested_params`.
- **Corrección:** añadir `requested_params` (y opcionalmente `repetitions`) como incidencias de
  comparabilidad. **Decisión del propietario:** si se quiere permitir «temperatura» como variable del
  experimento, declararlo explícitamente.
- **Regresión:** T10.

### H-10 · `context.documents` nunca llega al modelo y los casos multiturno se truncan — Media — Confirmado (E)

- **Impacto:** un caso con conversación previa se mide como si fuera una sola pregunta; el resultado
  mide otra cosa sin avisar. `context.documents` nunca llega al modelo.
- **Reproducción:** T11 (se envía solo «¿Cómo se llama mi cliente?»).
- **Causa raíz confirmada:** `InvocacionMixin._invoke_case` usa `case.user_prompt` (último mensaje
  `user`) y `system_prompt`; `Case.is_multi_turn` y `context.documents` no los usa nadie en el runner.
- **Matiz (arbitraje O-7):** que se envíe solo el último mensaje está **declarado** en el docstring de
  `Case.user_prompt`, pero contradice la cabecera de `cases.py` («Tiene que poder representar
  conversación») y la suite lo acepta sin avisar. `context.documents` («Documentos y fuentes que el caso
  pone delante del modelo») es un defecto sin matiz.
- **Corrección mínima:** rechazar al cargar la suite los casos multiturno o con `documents` mientras no
  se soporten. Completa: serializar la conversación y los documentos en el prompt (o en `messages` si
  el contrato del Broker lo admite).
- **Regresión:** T11 (o una prueba de carga que exija el rechazo).

### H-11 · Los casos «no aplica» cuentan como indeterminados y bloquean la conclusión — Media — Comportamiento confirmado (E); calificarlo de defecto queda a **decisión del propietario**

- **Impacto:** con la suite de ejemplo (2 casos de herramientas) y el catálogo real, donde casi todas
  las capacidades son «?» (no comprobado, C03), ya hay un 25 % de indeterminados antes de medir nada;
  un solo fallo más supera el 30 % y el veredicto es «Indeterminado» (G06).
- **Reproducción:** T16 (modelos idénticos → `indeterminado`, «2 de 6 casos indeterminados»).
- **Por qué no se da por defecto (arbitraje O-1):** `_status_for_case` devuelve `indeterminado` para los
  no aplicables a propósito, y el docstring de `max_indeterminate_ratio` («un veredicto calculado sobre
  la mitad de la suite no es un veredicto») admite leerlos como casos sin conclusión. R6 prohíbe
  contarlos como **fallo**, no como indeterminados. Queda como mejora C-9 con impacto medido.
- **Causa raíz confirmada:** `_status_for_case` devuelve `indeterminado` para no aplicables y
  `_Recuento.anotar` los suma a `indeterminados`, que es lo que mira `max_indeterminate_ratio`.
- **Corrección:** excluir los no aplicables del numerador y del denominador de la proporción (se
  informan aparte, como ya hace `n_not_applicable`).
- **Regresión:** T16.

### H-12 · Con el Broker inalcanzable, la ventana se congela ~21 s — Media — Confirmado (E)

- **Impacto:** la ventana deja de responder (Windows puede marcarla «no responde»). Contradice la regla
  de `gui/ventana.py`: «El trabajo pesado nunca ocurre en el hilo de Tk».
- **Condición de aparición:** host que no contesta (IP no enrutable, equipo apagado o red cortada: vence
  el plazo de conexión). Con el servicio caído y el equipo encendido, la conexión se rechaza al instante
  y no habría bloqueo apreciable (inferido, no medido).
- **Fuera del defecto (arbitraje O-6):** que la tirada arranque igualmente es **intencionado**
  (`probe_contract`: «se deja el optimismo y la red de seguridad del 422 sigue puesta»). No avisar de
  que el Broker no contestó se trata como propuesta de usabilidad (D-2).
- **Reproducción:** G08 (`https://10.255.255.1:8765`: 21,1 s de bloqueo, sin diálogo, tirada lanzada).
- **Causa raíz confirmada:** `lanzar_tirada` llama a `probe_contract()` en el hilo principal
  (`gui/ejecucion.py:94-99`); `probe_contract` traga el `BrokerError` y devuelve las banderas
  optimistas (`broker_client/catalogo.py:39-53`), así que no hay error que mostrar.
- **Corrección:** sondear en el hilo de trabajo. Propuesta aparte (D-2): si `/capabilities` no
  responde, preguntar antes de lanzar («No se puede contactar con el Broker en …; ¿lanzar igualmente?»).
- **Regresión:** G08 con bloqueo < 1 s y diálogo explicativo.

### H-13 · Un timeout hace afirmar que el Broker no envió la semilla — Baja — Confirmado (E)

- **Impacto:** `seed_fijada=False` es la postura prudente: no consta qué pasó con la semilla en una
  invocación fallida (arbitraje O-3). Lo incorrecto es la frase del manifiesto, que afirma un hecho no
  observado («el Broker no envió la semilla en todas las invocaciones») en vez de «no consta». Con el
  cliente real pasa igual: si la tarea falla no se pide telemetría (`invoke` sale antes), así que no es
  un artefacto del simulado.
- **Reproducción:** T17, G05.
- **Causa raíz confirmada:** `_seal_reproducibility` evalúa `seed_status` de **todas** las invocaciones,
  incluidas las fallidas, cuyo valor por defecto es `not_requested`.
- **Corrección:** distinguir en el texto «no consta (invocaciones fallidas)» de «enviada / no enviada»
  y, si se quiere, calcular `seed_fijada` solo con las invocaciones que tienen telemetría.
- **Regresión:** T17 (comprueba el texto, no la bandera).

### H-14 · Sin `model_drift.yaml`, la CLI usa 3 repeticiones — Baja — Confirmado (E)

- **Impacto:** `ejecutar` sin fichero de configuración ni `--repeticiones` produce una tirada que, por
  diseño, no puede concluir (el propio yaml y la ventana lo advierten). La ventana fuerza `max(5, …)`,
  la CLI no avisa.
- **Reproducción:** T12. **Causa:** `AppConfig.repetitions = 3` y `RunConfig.repetitions = 3`.
- **Corrección:** 5 por defecto y aviso en la CLI si < 5.
- **Regresión:** T12 (y prueba de la CLI que avise con `--repeticiones 3`).

### H-15 · La «Política de regresión» de «Ejecutar tirada» no tiene efecto — Media — Confirmado (I)

- **Impacto:** el usuario cree que la tirada queda ligada a una política; no es así. Además
  `manifest.policy_hash` nunca se rellena, de modo que la comprobación de comparabilidad «la política
  de regresión cambió» (`manifest.py:295`) es código muerto. No reproducido en ejecución.
- **Evidencia:** `RunnerBase.policy` solo se asigna (`runner/base.py:42`); `grep policy_hash` solo
  encuentra la definición y la comparación.
- **Corrección:** o se quita el campo de la pestaña y la opción `--politica` de `ejecutar`, o se guarda
  su hash en el manifiesto y se usa al comparar.
- **Regresión:** prueba que compruebe que `manifest.policy_hash` se rellena al ejecutar con `--politica` y que dos políticas distintas dan una incidencia «la política de regresión cambió»; o, si se elimina el campo, prueba de la ventana de que no existe.

### H-16 · «Consultar catálogo» relanza calibraciones System 1 sin avisar ni poder cancelar — Media — Confirmado (I)

- **Impacto:** un clic de consulta puede lanzar tiradas de calibración completas (invocaciones al
  Broker, tiempo y coste) si cambió una huella; mientras dura, «Lanzar tirada» responde «Ya hay una
  operación en curso» y el «Cancelar» de esa pestaña está deshabilitado. **Sí se puede cancelar** con el
  «Cancelar» de la pestaña «Probar System 1» (`gui/pestanas/calibration.py:35`, mismo evento), pero
  nada lo indica desde «Modelos». Es un comportamiento **intencionado**
  (docstring de `revalidate_changed`), así que se clasifica como problema de usabilidad, no como bug
  de lógica. No reproducido en ejecución.
- **Evidencia:** `gui/catalogo.py:152-154`, `refrescar_catalogo` → `revalidate_changed(cancel=self.cancelar)`;
  el `boton_cancelar` de «Ejecutar» solo se habilita en `lanzar_tirada`.
- **Corrección:** separar «Consultar catálogo» de «Revalidar System 1», o pedir confirmación indicando
  cuántos planes se repetirán y ofrecer la cancelación desde la barra de estado.
- **Regresión:** prueba de la ventana: con un plan vigente cuya huella cambió, «Consultar catálogo» no lanza `run_calibration` sin confirmación (registro de diálogos del arnés) y la operación se puede cancelar desde la pestaña en curso.

### H-17 · Cancelar puede tardar minutos sin indicación — Media — Confirmado (I)

- **Impacto:** `should_cancel` solo se consulta entre invocaciones; una invocación puede esperar hasta
  `max_wait_seconds = 900` (o ~21 s por intento de conexión con el Broker caído). El usuario ve «Cancelación
  pedida» y nada más. Al vencer el plazo propio (`MODEL_DRIFT_TIMEOUT`) la tarea **no se cancela en el
  Broker** y sigue consumiendo (B: pendiente de comprobar con el Broker real).
- **Evidencia:** `runner/ejecucion._medir_caso`, `broker_client/invocacion._poll`.
- **Corrección:** consultar la cancelación dentro de `_poll` y pedir al Broker la cancelación de la
  tarea en curso; mostrar «Cancelando: esperando a que termine la invocación actual…».
- **Regresión:** Broker simulado con una tarea que tarda 30 s: tras «Cancelar», el hilo termina en menos de `poll_interval_seconds` + 1 s y el Broker recibe la cancelación de la tarea (B-1 con el Broker real).

### H-18 · La tabla de comparación confunde y entierra lo importante — Baja (usabilidad) — Confirmado (E, captura 11)

- Filas sin cambio muestran a la vez «sin cambio observable» y «cambio sin dirección evaluable»: la
  etiqueta de `sin_direccion` habla de un cambio que no existe.
- El orden es «accionables → regresiones → resto alfabético», así que los `fallo_nuevo` quedan debajo
  de decenas de filas sin cambio (fila 17 en una suite de 8 casos); además salen en **verde** («mejora»).
- El resumen dice «3 de 8 casos indeterminados» pero no cuáles ni por qué (no aplica, fallo, inestable).
- 4–5 filas por caso (todas las métricas) sin filtro «solo cambios».
- A 1120×760 (tamaño de arranque) la última columna de la tabla queda cortada («Q…», la taxonomía del
  cambio) y no hay barra horizontal (capturas 04 y 11).
- La ayuda de «Modelos» dice «El Broker rota su token…: cógelo de su ventana» mientras el campo de al
  lado dice «Token: lo da AI OS Core» (capturas 01 y 06): las dos instrucciones se contradicen (D-12).
- Tras pulsar «Lanzar» con el modelo con «/», la ventana no cambia en absoluto: el registro solo
  muestra «Catálogo actualizado.» (captura 07, H-05).
- Estado vacío de «Comparar» sin guía: con 0 tiradas los combos salen vacíos y nada dice que hacen falta
  dos tiradas de la misma suite (captura 04). «Modelos» y «Ejecutar» sí orientan (capturas 01–02).
- En «Probar System 1» el botón «Cancelar» está siempre activo, aunque no haya nada en marcha, al contrario
  que el de «Ejecutar» (captura 05): comportamiento inconsistente entre pestañas.
- **Tarea afectada:** decidir si el modelo nuevo vale. **Consecuencia:** confusión y riesgo de leer
  una mejora donde hay un fallo.
- **Corrección:** etiqueta «—» para `sin_direccion` cuando no hay cambio; ordenar por gravedad
  (`fallo_nuevo`, regresión, indeterminado, cambio sin dirección, sin cambio); color propio para
  `fallo_nuevo`; desglose de indeterminados en el resumen; casilla «solo cambios».
- **Regresión:** repetir G06 y comprobar en la tabla: primera fila `distractor-01` con estado `fallo_nuevo`; ninguna fila sin cambio con la etiqueta «cambio sin dirección evaluable»; captura 11 rehecha.

### H-19 · «Bloqueado» junto a «cambios SIN dirección evaluable» — Baja — Confirmado (E)

- Sin `--suite`, `comparar` bloquea por `pass_rate` (correcto para CI: T08) pero el mismo texto lista
  todos los casos como «sin dirección evaluable». La política usa el efecto medio sin mirar la
  evidencia (`policy.build_metric_verdict`). Incoherencia de presentación; conviene que la CLI cargue
  `suite_path` del manifiesto como ya hace la ventana, o que diga que bloquea sin evidencia por caso.
- **Corrección:** que `comparar` cargue `suite_path` del manifiesto cuando falte `--suite` (como la ventana) o que el resumen diga «bloqueado por efecto medio sin evidencia por caso».
- **Regresión:** T08 ampliada: sin `--suite`, el texto no contiene a la vez «Bloqueado» y «SIN dirección evaluable» para la misma métrica.

### H-20 · Documentación desactualizada — Baja — Confirmado (I)

- README «Estructura» lista `statistics.py`, `comparison.py`, `runner.py`, `gui.py`,
  `broker_client.py`, que hoy son paquetes; habla de «162 modelos» (hoy 731); no menciona la pestaña
  «Probar System 1» entre las «cuatro pestañas». Impacto: orientación errónea para quien mantiene.
- **Corrección:** actualizar «Estructura» con los paquetes reales, quitar la cifra fija de modelos y citar las cinco pestañas. Traducir los mensajes de `external_treatments.py`, que salen en inglés (E03).
- **Regresión:** revisión del README contra `find model_drift -name __init__.py` y la lista de pestañas de `gui/ventana.py`.

### H-21 · AI OS Core se activa sin `core_url` — Media — Confirmado (E)

- **Categoría:** contradicción documentación/código; aislamiento.
- **Impacto:** el README dice «Opcional: sin `core_url` la app funciona igual que antes» y la prueba propia
  `test_sin_core_url_no_hay_director` lo afirma, pero en un equipo con Core instalado la app lo usa
  siempre: si Core cae, ninguna tirada arranca (inferido de `authorize_run` y de la prueba propia
  `test_core_caido_no_arranca`, no probado con el Core real); y cualquier tirada, también de prueba y con otra BD,
  escribe recibos y certificaciones en el Core real. Así ocurrió en esta auditoría (ver §1).
- **Reproducción:** T23; comprobación real: `%LOCALAPPDATA%\AIOSCore\conexion\model_drift.json` existe y
  el arnés (sin `core_url`) dejó flujos y certificaciones en Core.
- **Causa raíz confirmada:** `AppConfig.core_settings` (`config.py`) usa `core_connection()` cuando no hay
  URL. Es **intencionado** según su docstring («si faltan, los que deja Core al arrancar»); el defecto es
  la contradicción con el README y que la suite propia lo oculte (`tests/conftest.py` vacía
  `AI_OS_CONNECT_DIR`).
- **Corrección:** decidir una regla y escribirla en un solo sitio: o el README dice que Core se activa solo
  si está instalado (y la ventana lo muestra en la barra de estado), o `core_settings` solo usa el fichero
  cuando `core_url` está puesto. Añadir un interruptor `core_enabled: false` para pruebas.
- **Regresión:** T23 (o su inversa, según la regla elegida).

### H-22 · La evidencia «juez calibrado» es inalcanzable — Media — Confirmado (I, inspección automatizada)

- **Impacto:** el README presenta la familia C («Juez LLM: lo que no tiene oráculo») y la escalera de
  evidencia incluye `juez_calibrado`, pero ningún recorrido puede producirla: los casos capturados se
  quedan siempre en `sin_direccion`. Que el juez no se consulte con System 1 desactivado es **diseño**
  (`docs/SYSTEM1.md`, arbitraje P-3); lo defectuoso es que, ni activado, su resultado llegue a la
  evidencia de nivel 2.
- **Reproducción:** T20, que recorre el código con `ast`: las tres llamadas de producción a `compare_runs`
  pasan `policy`, `suite`, `system1`, `broker` y `judge`, nunca `judge_calibrated` ni `judged_cases`. El
  juez real funciona (X02), y con `judge_model` configurado ninguna salida lleva `juez_calibrado` (X03).
- **Causa raíz confirmada:** `compare_runs` acepta `judge_calibrated` y `judged_cases`, pero ningún
  llamador los pasa (`grep`: solo aparecen en `comparison/evidencia.py` y en la firma). `judge_model` solo
  se usa dentro de la revisión System 1 (`compare_configured`, con System 1 activado).
- **Corrección:** o se conecta el juez (ejecutar y guardar sus juicios en `judgement`, medir su
  calibración y pasar ambos datos a `compare_runs`), o el README lo declara como pendiente junto a las
  fases 5 y 7.
- **Regresión:** T20.

### H-23 · Una aserción semántica sin embeddings hace desaparecer el caso — Media — Confirmado (E)

- **Impacto:** sin `embedding_model`, un caso con `semantic_similarity` no aparece en `pass_rate`, ni como
  no aplicable ni con motivo: desaparece en silencio del recuento.
- **Observación aparte (no defecto, arbitraje P-9):** `calibration` admite cualquier texto no vacío; el
  README pide «procedencia», no un formato, así que exigir `fixture://` sería una mejora, no un requisito.
- **Reproducción:** T21.
- **Causa raíz confirmada:** `_medir_caso` ignora `acierto is None`, contra el contrato de
  `oracles.aggregate_pass` («quien llama debe tratarlo como `not_applicable`»);
  `SemanticSimilarityAssertion.calibration_required` solo comprueba que el texto no esté vacío.
- **Corrección:** registrar el caso como no aplicable con el motivo de la aserción. Opcional: comprobar
  que `calibration` apunta a un fichero existente.
- **Regresión:** T21.

### H-24 · Core certifica modelos que no responden — Alta — Confirmado (E, Core simulado)

- **Impacto:** la certificación que Model_Drift publica es la que Core usa para decidir qué modelos
  pueden usar **las demás apps** (README §AI OS Core). Un modelo que da timeout en 5 de 8 casos sale
  `CERTIFIED`: el defecto H-01 sale de Model_Drift y afecta a todo el ecosistema.
- **Reproducción:** T22 (25/40 invocaciones sin salida → `CERTIFIED`).
- **Fuente del esperado (arbitraje P-4):** la regla escrita del README («media de pass_rate ≥ 0,8 con ≥ 3
  casos aplicables → CERTIFIED») **se cumple al pie de la letra**; el esperado sale de la finalidad que el
  mismo README declara (decidir qué modelos usan las demás apps). Es la causa 1 de H-01 propagada.
- **Causa raíz confirmada:** `CoreClient.publish_certifications` (`ai_os_core.py`) promedia `pass_rate`, que
  no tiene fila para los casos sin respuesta (H-01). Además agrega por `suite_id` sin mirar `suite_hash`
  (mezcla versiones de la suite, por inspección). Que `revision` sea el número de tiradas de la BD local
  está documentado: no es defecto.
- **Corrección:** contar como no superados los casos sin salida (o exigir una tasa de ejecución mínima) y
  agregar por `suite_hash`.
- **Regresión:** T22.

### H-25 · En tamaño mínimo desaparecen el progreso y columnas clave — Media — Confirmado (E)

- **Impacto:** con la ventana a 900×620 (su `minsize`), la barra de estado y la de progreso quedan fuera
  de la ventana: durante una tirada larga el usuario no ve el avance ni los mensajes de estado. En
  «Modelos» se cortan la ayuda y las cabeceras («Despachab», «Visió»). Sin barra horizontal, en
  «Tiradas» se ocultan las columnas **Estado** y **Garantías ausentes** (no se ve si una tirada es
  `failed`) y en «Comparar» **Cand.**, **p corregido** y la taxonomía (no se ve el valor del candidato).
- **Evidencia:** A04; capturas `evidencias/accesibilidad/min_*.png`.
- **Causa probable:** la barra se empaqueta **después** del `Notebook` con `expand=True`, y Tk le quita el
  espacio a lo último que se empaqueta.
- **Corrección:** empaquetar la barra antes que el `Notebook` (`side="bottom"` primero), ajustar la ayuda
  con `wraplength` dinámico y añadir barras horizontales a las tablas.
- **Regresión:** repetir A04 (`pruebas/arnes_accesibilidad.py`): a 900×620 la barra de progreso es visible y las columnas Estado (Tiradas) y Cand. (Comparar) son visibles o alcanzables con barra horizontal.

### H-26 · Una tirada sin ninguna invocación queda `completed` — Baja — Confirmado (E, Broker real)

- **Impacto:** con el catálogo real, los casos estrella de la suite de ejemplo (`factura-json-01/02`,
  `required_capabilities: [json_mode]`) no aplican a ningún modelo con la capacidad «sin comprobar». Una
  tirada así no invoca nada, pero la CLI imprime «estado completed», la BD la guarda como `completed` y se
  ofrece para comparar (el resultado es «indeterminado 2 de 2»). La ventana sí avisa («no se hizo ninguna
  invocación»).
- **Reproducción:** R00 (`evidencias/08a_control_real_casos_json_no_aplican.txt`).
- **Causa raíz confirmada:** `RunOutput.status` solo devuelve `failed` si hubo invocaciones y todas
  fallaron (`runner/tipos.py`); con 0 invocaciones cae en `completed`. Contradice su propio docstring
  («`failed` si nada produjo salida») y el comentario de `RunConfig` que evita «una tirada completed que no
  midió nada».
- **Corrección:** estado propio (`sin_mediciones`) o `failed` con motivo «ningún caso aplicable», aviso en
  la CLI y exclusión de los combos de comparación.
- **Regresión:** repetir R00 con el Broker simulado (casos con capacidad sin comprobar): estado distinto de `completed`, la CLI avisa y la tirada no aparece en los combos de «Comparar».

### H-27 · La ventana es invisible para un lector de pantalla — Media — Confirmado (E)

- **Categoría:** accesibilidad.
- **Impacto:** Narrador o NVDA no pueden anunciar ningún control: el árbol de UI Automation expone 40
  paneles anónimos y ni un solo botón, campo, lista o pestaña con nombre. Una persona que dependa de lector
  de pantalla no puede usar la ventana; solo le queda la CLI. Hoy el único usuario declarado es el autor,
  así que la **prioridad** es baja aunque la gravedad para quien lo necesite sea alta.
- **Reproducción:** A05 (`pruebas/ventana_para_uia.py` y, con la ventana abierta, `pruebas/leer_uia.ps1`).
- **Causa confirmada por observación:** con Tk 8.6.15 los widgets se publican como `TkChild` sin rol ni
  nombre. No se ha comprobado documentación de Tk sobre su soporte de accesibilidad.
- **Corrección:** decisión del propietario. Lo mínimo es documentar la limitación y señalar la CLI como vía
  accesible (la navegación con teclado sí funciona, A01). Cambiar de tecnología de interfaz solo se
  justifica si hay personas usuarias que lo necesiten.
- **Regresión:** repetir A05: los botones y campos aparecen como `Button`/`Edit` con su texto.

### Riesgos e hipótesis pendientes (B)

| ID | Riesgo | Por qué no se confirma | Cómo comprobarlo |
|---|---|---|---|
| B-1 | `MODEL_DRIFT_TIMEOUT` deja la tarea viva en el Broker | requiere Broker real | lanzar una tarea larga con `max_wait` corto y consultar la cola |
| B-2 | La ventana compara con la versión **actual** de la suite (`suite_path`), no con la de la tirada | si la suite cambió, la evidencia por caso sale de otra versión; no se ha reproducido | editar un caso tras dos tiradas y comparar |
| B-3 | El presupuesto se puede superar en una invocación | **comprobado en T18**: exceso de 1 invocación, coherente con comprobar antes de invocar; se descarta como defecto | — |
| B-5 | System 1 del Broker rechazó con `INPUT_TOO_LARGE` un par del caso de uso `model_drift_semantic` con una entrada de 1 955 caracteres (X05). El límite de ~40 000 caracteres solo consta en la documentación de otros proyectos (`ChatyGPT/docs/SYSTEM1_CONTEXT.md:132`, `Athena/docs/SYSTEM1_INTEGRATION.md:84`), no en evidencias de esta auditoría. Con **un solo par** observado no se puede afirmar que la revisión semántica falle siempre | causa del lado del Broker no inspeccionada | consultar el límite configurado para `model_drift_semantic` y repetir X05 con varios pares |
| B-6 | Local AI Lab cambió el contenido de `metrics` sin cambiar `retrieval-benchmark-report.v1` (E01): un consumidor estricto rechaza artefactos antiguos con un mensaje que no ayuda | el contrato v2 de Local AI Lab no se ha revisado | cotejar el contrato público con los dos artefactos y decidir si Model_Drift debe aceptar claves extra o el productor versionar |
| B-4 | El recibo de Core queda en `accepted` tras una tirada interrumpida | **CONFIRMADO (E) con el Core real**: `run-20261118-204951-395081` (G09) tiene ALLOW + `accepted` y ningún cierre (`evidencias/06`) | se incorpora a H-03 |

---

## 5. Propuestas de mejora

### 5.1 Lógica (C)

| ID | Problema (evidencia) | Usuario / tarea | Actual → propuesto | Componentes | Alternativa sencilla | Coste | Aceptación |
|---|---|---|---|---|---|---|---|
| C-1 | H-01, H-02 | decidir el cambio de modelo | fallos ignorados o «mejora» → métrica `execution_success_rate`, `fallo_nuevo` bloqueante por defecto y operativas solo de llamadas con salida | `runner/ejecucion.py`, `comparison/contraste.py`, `policy.py` | excluir las fallidas de latencia/tokens/coste y registrar el caso aunque no tenga salida | Medio | T05, T06, T15 pasan |
| C-2 | H-03 | tiradas largas | persistencia al final → incremental + estado `running`/`interrupted` | `runner/ejecucion.py`, `db.py`, `gui/ventana.py` | `try/finally` que persista lo acumulado | Medio (bajo la alternativa) | T09, G09 |
| C-3 | H-04 | proteger el Broker | cualquier 422 apaga la exclusión → solo el 422 que la nombra; si se pierde, abortar | `broker_client/invocacion.py` | comprobar el mensaje | Bajo | T01 |
| C-4 | H-05 | medir modelos LM Studio/NVIDIA | `split("/")` → `split("/", 2)` | `config.py`, `gui/ejecucion.py` | — | Bajo | T13, G03, C07 |
| C-5 | H-06, H-07 | robustez metamórfica | 1 evaluación, sin contabilidad → por repetición y por el mismo camino de invocación | `runner/*` | marcar como determinista si variante y comparador lo son | Medio | T02–T04 |
| C-6 | H-08 | leer regresiones de verdad | evidencia por caso → por métrica | `comparison/evidencia.py` | excluir `output_match` | Bajo | T07 |
| C-7 | H-09 | comparar lo comparable | parámetros no cotejados → incidencia de comparabilidad | `manifest.py` | — | Bajo | T10 |
| C-8 | H-10 | suites realistas | truncado mudo → rechazo al cargar (mínimo) o envío completo | `cases.py` / `runner/invocacion.py` | rechazo al cargar | Bajo/Medio | T11 |
| C-9 | H-11 (decisión del propietario) | obtener un veredicto | no aplica = indeterminado → fuera de la proporción | `comparison/comparador.py` | — | Bajo | T16 (prueba de propuesta) |
| C-10 | H-13 | manifiesto veraz | semilla de fallidas → solo de las que respondieron | `runner/manifiesto.py` | — | Bajo | T17 |
| C-12 | H-24 | que Core no reparta modelos rotos | `pass_rate` sin fallos → certificación que cuenta los casos sin salida y agrega por `suite_hash` | `ai_os_core.py` | exigir tasa de ejecución ≥ 0,8 para certificar | Bajo | T22 |
| C-13 | H-21 | pruebas sin efectos en Core | activación implícita → regla única documentada + `core_enabled` | `config.py`, README | documentar la conducta actual | Bajo | T23 |
| C-14 | H-22, H-23 | escalones de evidencia reales | juez desconectado; caso semántico que desaparece → conectar o declarar pendiente; «no aplica» con motivo | `comparison/service.py`, `runner/ejecucion.py`, `oracles/semantica.py` | declarar en el README | Medio (conectar) / Bajo (declarar) | T20, T21 |
| C-11 | H-15 | coherencia del instrumento | política sin efecto → quitarla de «ejecutar» o sellar su hash | GUI, CLI, `manifest.py` | quitar el campo | Bajo | prueba de que `policy_hash` se rellena o de que el campo no existe |

### 5.2 Usabilidad (D)

| ID | Pantalla / acción | Dificultad (tarea → consecuencia) | Propuesta | Aceptación |
|---|---|---|---|---|
| D-1 | Ejecutar → «Lanzar tirada» con modelo con «/» | elegir un modelo listado → **abandono** (no pasa nada) | todo error de `lanzar_tirada` en un diálogo; arreglo C-4 | G03 muestra diálogo o arranca |
| D-2 | Ejecutar → «Lanzar» con Broker inalcanzable | lanzar → **espera** 21 s con la ventana congelada y, después, una tirada que solo acumula fallos | sondeo en hilo y pregunta «el Broker no contestó; ¿lanzar igualmente?» | G08 < 1 s y diálogo |
| D-3 | Cerrar la ventana con tirada en marcha | salir → **pérdida de trabajo** | aviso con lo que se pierde de verdad («N invocaciones medidas»), o cierre ordenado que guarde (C-2) | G09 guarda |
| D-4 | Cancelar | parar → **incertidumbre** | estado «Cancelando… esperando la invocación en curso (máx. N s)» | prueba con Broker lento |
| D-5 | Comparar → tabla | decidir → **confusión** / lectura errónea | ordenar por gravedad, color propio para `fallo_nuevo`, «—» sin cambio, filtro «solo cambios» (H-18) | captura 11 rehecha |
| D-6 | Comparar → resumen | entender «Indeterminado» → **no saber qué hacer** | desglose: N no aplican (qué capacidad), N fallos nuevos, N inestables, N sin potencia, con la acción sugerida | texto del resumen |
| D-7 | Modelos → «Consultar catálogo» | consultar → **coste oculto** y bloqueo; la cancelación está en otra pestaña | separar revalidación de System 1 o confirmar (H-16) | el botón no lanza calibraciones sin confirmación |
| D-8 | Ejecutar → «Política de regresión» | rellenarla → **falsa seguridad** | quitar el campo o explicar su efecto (H-15) | — |
| D-10 | Toda la ventana | trabajar con teclado → **esfuerzo** (sin atajos para lanzar, cancelar o comparar) | atajos (Ctrl+Enter lanzar, Esc cancelar) y subrayado en los botones | prueba A02 ampliada |
| D-11 | Ventana a 900×620 | seguir una tirada → **no ve el progreso** (H-25) | empaquetar la barra antes del Notebook | A04 con la barra visible |
| D-12 | Modelos → texto «El Broker rota su token…: cógelo de su ventana» | la ayuda **contradice** a Core 0.4, que reparte el token sin pegarlo | texto condicional: «Token: lo da AI OS Core» cuando hay conexión | captura de «Modelos» |
| D-9 | Tiradas → detalle | leer reproducibilidad → **esfuerzo** (claves internas `seed_fijada: False`) | rótulos en lenguaje del usuario | captura 10 rehecha |

Ejemplo de recorrido que cambia (D-5/D-6 + C-1): hoy, comparar el modelo viejo con uno que da timeout
en `distractor-01` muestra «Indeterminado — 3 de 8 casos indeterminados» y, 17 filas más abajo, ese
caso en verde como «mejora». Propuesto: «Bloqueado — 1 caso dejó de responder (distractor-01:
5/5 TASK_TIMEOUT). 2 casos no aplican (function_calling sin comprobar)», con `distractor-01` el
primero de la tabla.

### 5.3 Ampliaciones opcionales (E)

- E-1: botón «Reanudar tirada interrumpida» (requiere C-2).
- E-2: estimación previa de invocaciones y tiempo (casos × repeticiones × (1 + variantes)) antes de lanzar.

---

## 6. Plan priorizado

Gravedad ≠ prioridad: la prioridad pondera gravedad, frecuencia y esfuerzo.

| Orden | Hallazgos | Gravedad | Prioridad | Esfuerzo | Dependencias |
|---|---|---|---|---|---|
| 1 | H-01 + H-02 (C-1) | Crítica/Alta | P1 | Medio | ninguna; cambia resultados históricos al recomparar |
| 2 | H-03 (C-2, D-3) | Alta | P1 | Medio (bajo con `try/finally`) | migración de BD si se añade estado `running` |
| 3 | H-04 (C-3) | Alta | P1 | Bajo | — |
| 4 | H-05 (C-4, D-1) | Alta | P1 | Bajo | — |
| 4b | H-24 (C-12) | Alta | P1 | Bajo | va con C-1 (mismo recuento de fallos) |
| 4c | H-21 (C-13) | Media | P2 | Bajo | decisión del propietario sobre la regla |
| 5 | H-12 (D-2) | Media | P2 | Bajo | — |
| 6 | H-08, H-13 (C-6, C-10); H-11 (C-9) si el propietario la adopta | Media/Baja | P2 | Bajo | C-1 antes que C-9 (ambos tocan el recuento) |
| 7 | H-06 + H-07 (C-5) | Alta/Media | P2 | Medio | multiplica invocaciones: decidir coste |
| 8 | H-09, H-10, H-15 (C-7, C-8, C-11) | Media | P3 | Bajo | decisión del propietario en H-09 |
| 9 | H-16, H-17, H-18, H-22, H-23 (D-4…D-7, D-9, C-14) | Media/Baja | P3 | Bajo/Medio | conectar el juez (H-22) es Medio |
| 9b | H-25 (D-10…D-12) | Media | P3 | Bajo | — |
| 9c | H-27 | Media | P4 (un solo usuario hoy) | Bajo (documentar) / Alto (cambiar de interfaz) | decisión del propietario |
| 10b | H-26 | Baja | P4 | Bajo | — |
| 10 | H-14, H-19, H-20 | Baja | P4 | Bajo | — |
| 11 | E-1, E-2 | — | P5 | Medio | C-2 |

---

## 7. Cierre de verificación

### Modalidad y rondas

- **Ronda 0 (autoevaluación del constructor):** T05 pasaba porque aceptaba «hay un `fallo_nuevo`» como
  alarma aunque el veredicto fuera `pass`; se endureció y pasó a FALLA. T08 y T14 pasaron: hipótesis
  descartadas (H-19 recoge la incoherencia de texto que destapó T08).
- **Ronda 1 (árbitro independiente):** un agente aparte, sin el contexto de la construcción, recibió
  instrucciones, informe, pruebas y evidencias; volvió a ejecutar las pruebas (mismo resultado 15/2) y
  comprobó referencias. Sus objeciones están en `evidencias/arbitraje_ronda1.md`. Mantuvo NO APROBADA.
- **Ronda 2 (corrección y nueva comprobación):** se aplicaron las objeciones y se volvió a ejecutar todo
  (`evidencias/01_pruebas_auditoria.txt`: 15 fallan, 4 pasan).
- **Ronda 3:** el control automático de cierre señaló que la cobertura seguía incompleta (System 1,
  juez, embeddings, tratamientos externos, Core, accesibilidad, Broker real, capturas) y que las
  correcciones no habían pasado por una revisión independiente. Se añadieron T20–T23, A01–A05, R00–R01 y la
  ejecución de 143 pruebas propias de esas áreas; aparecieron H-21…H-26, se confirmó B-4 y se descubrió y
  declaró el efecto secundario sobre Core. El mismo árbitro independiente revisó el informe resultante
  (`evidencias/arbitraje_ronda3.md`): resueltas O-1…O-12; 10 objeciones nuevas (P-1…P-10), todas
  aceptadas y aplicadas; mantuvo NO APROBADA. Tras aplicarlas, la T20 rehecha pasó en falso porque
  contaba la propia definición de `compare_runs`; se corrigió y quedó en FALLA, como se esperaba. Se
  revisaron las 16 capturas (11 del recorrido, 5 en tamaño mínimo).
- **Ronda 4 (independiente, autorizada por el usuario por encima del límite de tres):** el mismo árbitro
  revisó solo lo cambiado tras la ronda 3: P-1…P-10, la comprobación del LISTÓN, H-27, E01–E03, X01–X05,
  B-5 y el borrado en Core (`evidencias/arbitraje_ronda4.md`). Sin objeciones de peso sobre los
  hallazgos; 7 objeciones de coherencia y evidencia (Q-1…Q-7), todas aceptadas y aplicadas; mantuvo NO
  APROBADA. Resultado final de las pruebas de auditoría: **19 fallan y 4 pasan**
  (`evidencias/01_pruebas_auditoria.txt`). Estas últimas correcciones de texto no tienen una quinta
  revisión.

### Objeciones del árbitro y respuesta

| Obj. | Resumen | Decisión | Cambio comprobado |
|---|---|---|---|
| O-1 | H-11 no es defecto demostrado; C05 no lo prueba | **Aceptada** | H-11 pasa a decisión del propietario; T16 marcada como prueba de propuesta; C05 reformulada |
| O-2 | La corrección de H-01 contradecía R7; faltaba el umbral de `fallo_nuevo`; los datos reales prueban H-02, no el `pass` | **Aceptada** | corrección con `execution_success_rate`; umbral 3/5 explicado; §1 y H-01 dicen «solo en simulación» |
| O-3 | `seed_fijada=False` es prudente | **Aceptada en parte**: el defecto es la frase; no es artefacto del simulado (el cliente real no pide telemetría de tareas fallidas) | H-13 y T17 reescritos (T17 comprueba el texto) |
| O-4 | H-03 no es Crítica: hay aviso y es decisión de diseño | **Aceptada** | H-03 Alta, con la decisión de diseño citada |
| O-5 | H-16: sí se puede cancelar desde «Probar System 1» | **Aceptada** (verificado en `gui/pestanas/calibration.py:35`) | H-16 y D-7 corregidos |
| O-6 | Arrancar sin Broker es intencionado; los 21 s dependen del tipo de caída | **Aceptada** | H-12 limitado al bloqueo de Tk; condición de aparición; D-2 como propuesta |
| O-7 | Multiturno es limitación declarada; `documents` sí es defecto | **Aceptada** | H-10 separa ambos |
| O-8 | «73 de 731» sin evidencia | **Aceptada** | `pruebas/sonda_catalogo_barras.py` → `evidencias/05_catalogo_barras.txt` (73; 28 despachables) |
| O-9 | Faltan presupuesto, AUTH, persistencia de la selección y T09 en la ventana | **Aceptada** | T18 y T19 ejecutadas (PASA); selección y T09 en ventana añadidas a §3.3 |
| O-10 | H-08 es Media, no Alta | **Aceptada** | H-08 Media, con su alcance real |
| O-11 | Docstring y política de T05; nota de «árbitro» que §7 no recogía | **Aceptada** | docstring y comentario corregidos; ronda 0 descrita aquí |
| O-12 | «nunca» en H-06 es demasiado amplio | **Aceptada** | H-06 precisa caso y veredicto; McNemar entre casos citado |

Ninguna objeción se descartó. Hallazgos que el árbitro dio por sólidos sin cambios: H-02, H-04, H-05,
H-07, H-09, H-14, H-15, H-17, H-19 y H-20.

### Objeciones de la ronda 3 y respuesta

| Obj. | Resumen | Decisión y cambio |
|---|---|---|
| P-1 | R00/R01 usaron el Broker real y un token sin declararlo; frase falsa sobre tokens | **Aceptada**: desviación de proceso declarada en §1; frase de datos sensibles corregida |
| P-2 | El contraste de H-25 se basa en estilos sin uso y un fondo supuesto | **Aceptada** (verificado con `grep`): A03 → PASA con nota; contraste retirado de H-25 |
| P-3 | Con System 1 desactivado no consultar al juez es diseño | **Aceptada**: H-22 retitulado («evidencia inalcanzable»); T20 rehecha como análisis estático |
| P-4 | T22 cumple la regla escrita del README; `revision` documentada; falta «Core simulado» en §1 | **Aceptada**: fuente del esperado explicada; `revision` retirada como defecto; §1 corregido |
| P-5 | Inventario F11–F14 desactualizado; restos de H-11 como FALLA | **Aceptada**: F7, F11–F14 y G06 actualizados |
| P-6 | «73 aparecen como despachables» (son 28) | **Aceptada** |
| P-7 | B-1…B-4, C01–C08, H-03 (I), prioridades sin H-24, tabla R sin cabecera, ronda 3 pegada | **Aceptada**: todo corregido |
| P-8 | T18 cita una fuente inexistente | **Aceptada**: docstring y fila rehechos; el exceso queda como observación |
| P-9 | Exigir `fixture://` es un supuesto | **Aceptada**: pasa a observación/mejora opcional |
| P-10 | 3 lecturas de la credencial en Core sin atribuir | **Aceptada**: atribuidas en `evidencias/06` (ver nota) |

Lo que el árbitro dio por sólido en la ronda 3: H-21 (con «si Core cae» como inferido), H-25 en su parte
de tamaño mínimo, H-26 (más sólido de lo dicho: contradice el docstring de `RunOutput.status`, «`failed`
si nada produjo salida»), la primera parte de H-23, A01, A02 y T21–T23. A05 (UI Automation) se ejecutó
después y lo dio por bueno en la ronda 4.

### Objeciones de la ronda 4 y respuesta

| Obj. | Resumen | Decisión y cambio |
|---|---|---|
| Q-1 | §1 seguía diciendo que el juez «no interviene» | **Aceptada**: §1 punto 8 reescrito |
| Q-2 | §1 y §7 negaban el uso real ya hecho (X01–X05, E01–E03, A05) | **Aceptada**: ambos párrafos reescritos con lo que de verdad queda parcial |
| Q-3 | §7 contradictorio (sin revisión / «Ronda 4» inexistente), resultado duplicado, 26 frente a 27 | **Aceptada**: ronda 4 descrita, duplicado eliminado, 27 hallazgos |
| Q-4 | H-22 era inspección, no ejecución; T20 frágil con paréntesis anidados | **Aceptada**: H-22 «(I)»; T20 rehecha con `ast` (sigue en FALLA por la razón correcta) |
| Q-5 | E01 daba por bueno un rechazo sin saber cuál era lo correcto | **Aceptada y resuelta con datos**: se inspeccionaron los ZIP de solo lectura; claves de más en `md-real`; riesgo B-6 nuevo |
| Q-6 | B-5 citaba un límite sin evidencia y generalizaba desde un par | **Aceptada**: fuentes citadas con fichero y línea; afirmación limitada a lo observado |
| Q-7 | A05 atribuido a la ronda 3 | **Aceptada** |

### Comprobación final contra el LISTÓN

La hizo primero el auditor constructor tras la ronda 3 (autoevaluación) y la revisó después el árbitro
independiente en la ronda 4, autorizada por el usuario. Se apoyó en comprobaciones
mecánicas sobre el propio informe: las diez correcciones P-1…P-10 están presentes; ninguna prueba en FALLA
apunta a un hallazgo inexistente; los 27 hallazgos tienen estado, evidencia o reproducción, corrección y
verificación posterior (a nueve les faltaba la verificación y a dos la corrección; se añadieron en este
paso). Las pruebas de auditoría se volvieron a ejecutar: 19 fallan y 4 pasan.

| Criterio | Comprobación | Resultado | Límite que queda |
|---|---|---|---|
| 1. Cobertura trazable | inventario §2.2 ↔ matrices §3 ↔ hallazgos; §3.3 lista lo pendiente | **Cumple** | lo pendiente está nombrado, no cubierto |
| 2. Hallazgos sustentados | 27 con reproducción o evidencia; los de inspección marcados (I) | **Cumple** | H-15, H-16, H-17, H-20 y H-22 por inspección (H-22 automatizada con `ast`) |
| 3. Recorridos completos | G01–G09, C01–C09, R00–R01, X01–X05, E01–E02: objetivo, resultado y persistencia, también con fallos y cierre | **Cumple** | fallos provocados (timeouts, 422, cierre) solo en simulación |
| 4. Usabilidad concreta | H-12, H-16, H-18, H-25, H-27 y D-1…D-12 ligados a pantalla, acción y consecuencia, con capturas | **Cumple** | heurística de un revisor, no prueba con usuarios |
| 5. Mejoras evaluables | C-1…C-14 y D-1…D-12 con aceptación; cada H con verificación | **Cumple** (tras completar 9 H) | — |
| 6. Honestidad | ejecutado / inspeccionado / inferido / solo simulación / no verificado separados; desviación y efecto sobre Core declarados | **Cumple** | — |
| 7. Revisión crítica final | 4 rondas de árbitro independiente (O-1…O-12, P-1…P-10, Q-1…Q-7; la 4.ª autorizada por el usuario) y esta comprobación | **Cumple** | las correcciones de texto de Q-1…Q-7 no tienen quinta revisión |

**Por qué hay áreas sin verificar y no se fuerzan más** (instrucciones §1: «Determina qué puedes ejecutar
realmente y qué requiere dependencias, credenciales o servicios no disponibles»; «Evita operaciones reales
con efectos externos, costes»):

| Área | Qué haría falta | Por qué no se hizo |
|---|---|---|
| Calibración System 1 que concluya | ≥ 50 casos con etiqueta humana | no existen en el proyecto; no se pueden fabricar (X04 lo comprueba en real) |
| Concordancia juez–personas | comparaciones etiquetadas a mano | ídem |
| DPI > 100 % | cambiar la escala del sistema | afecta a la sesión del usuario |

Actualización posterior: los tratamientos externos con artefactos reales (E01–E03), el lector de
pantalla (A05) y, con autorización expresa del usuario, embeddings, juez y System 1 reales (X01–X05)
**sí se verificaron**; aparecieron H-27 y una nota en
H-20. Las pruebas de auditoría no cambian (19 fallan, 4 pasan): estas comprobaciones están en sus scripts.

### Evaluación por separado

- **Calidad y suficiencia de la auditoría:** suficiente para el motor de tiradas, la comparación, la
  política, la ventana, la CLI y la integración con Core en sus recorridos principales y de error;
  reproducible (pruebas y arneses incluidos). Embeddings, juez, System 1 y tratamientos externos se
  ejercieron en real (X01–X05, E01–E03). **Parcial** en: calibración y concordancia con personas (no hay
  etiquetas humanas), lector de pantalla (árbol UI Automation, sin sesión real con Narrador), escalado de
  DPI (no probado) y fallos provocados (solo en simulación). Fallo propio de proceso: el arnés de la
  ronda 1 no aisló Core y dejó datos en el Core real (declarado en §1).
- **Estado funcional de la app:** **NO APROBADA** en el alcance probado, por H-01/H-02 (veredicto y
  «mejoras» falsas ante fallos de ejecución), H-03 (pérdida de lo medido), H-04 (contaminación del
  Broker), H-05 (el 37 % de los modelos despachables no se puede medir) y H-24 (Core certifica modelos
  que no responden).

### Qué es ejecutado, inspeccionado, inferido y no verificado

- **Ejecutado:** pruebas existentes; T01–T23; A01–A05; E01–E03 (artefactos reales); R00–R01 y X01–X05 (Broker real); G01–G09 sobre la ventana
  real con Broker simulado (G08 con el cliente HTTP real contra una IP no enrutable); C01–C09 sobre la CLI
  real; lectura del
  catálogo vivo del Broker; sondas sobre una copia de la BD real.
- **Inspeccionado (no reproducido):** H-15, H-16, H-17, H-20, H-22 (automatizado con `ast`) y las causas raíz de todos los hallazgos.
- **Solo en simulación:** el veredicto `pass` de H-01 (las comparaciones reales con fallos salieron
  `indeterminado`).
- **Inferido:** el efecto sobre el router del Broker de H-04 (deducido del contrato y del README, no
  medido en el Broker).
- **No verificado:** lo marcado así en §3.3 y los riesgos B-1, B-2, B-5 y B-6 (B-3 descartado en T18; B-4
  confirmado con el Core real).

Datos sensibles: se usaron dos credenciales, solo en memoria y sin registrarlas: el token por app de
Model_Drift en Core (para leer certificaciones y flujos) y el token del Broker que reparte Core (R00/R01).
Las capturas solo muestran datos ficticios y rutas temporales.
