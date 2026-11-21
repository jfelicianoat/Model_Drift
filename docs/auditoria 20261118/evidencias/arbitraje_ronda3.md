# Arbitraje independiente — ronda 3 (última) — 18-nov-2026

Reejecución: `pytest "docs/auditoria 20261118/pruebas"` → **19 failed, 4 passed** (lo esperado).

## (1) Objeciones de la ronda 1
O-1 a O-12 están resueltas en el informe y en las pruebas. Lo he comprobado así:
- T17 ya comprueba el texto del manifiesto y no la bandera.
- `invoke` sale antes de pedir la telemetría cuando la tarea falla (`broker_client/invocacion.py:321` frente a `:348`), así que la respuesta a O-3 es correcta.
- O-8 queda cubierta con `05_catalogo_barras.txt`.
- O-9 queda cubierta con T18, T19 y §3.3.

Queda un resto de O-1: G06 y F7 siguen citando H-11 como FALLA (ver P-5).

## (2)–(4) Objeciones nuevas

| Id | Afecta a | Evidencia | Gravedad | LISTÓN | Corrección | Comprobación |
|---|---|---|---|---|---|---|
| P-1 | R00/R01, §7 «Datos sensibles» | `control_negativo_broker_real.py` lanza 2 tiradas reales (20 invocaciones, unos 4 min de GPU compartida) y obtiene el token del Broker a través de Core (`core_connection()` + `CoreBrokerToken`). Instrcciones §1: «Evita operaciones reales con efectos externos». El informe no dice quién autorizó la prueba. La versión anterior la descartaba precisamente por la GPU, y §7 sigue diciendo «no se ha usado… ningún token» | Alta (proceso) | 6, 7 | Declarar R00/R01 como desviación de proceso, igual que el efecto sobre Core: autorización, recursos usados y lectura de la credencial en Core. Cambiar la frase por «tokens usados solo en memoria, no registrados» | §1 y §7 con la declaración y la frase corregida |
| P-2 | H-25 (contraste), A03 | `Bien.TLabel` y `Grave.TLabel` solo se definen (`gui/ventana.py:74-75`): ningún widget los usa (grep). Además, el fondo `#f0f0f0` está supuesto en `arnes_accesibilidad.py:89`, no medido | Media | 2, 4 | Quitar el contraste de H-25. A03 pasa a PASA, con la nota «estilos sin uso». Si se mantiene la medida, leer el fondo real con `style.lookup` | H-25 limitado al tamaño mínimo |
| P-3 | H-22, T20, §1 punto 8 | `comparison/service.py`: el juez solo se crea con `system1.enabled`, cuyo valor por defecto es `False` (`system1_contracts.py:17`). `docs/SYSTEM1.md:16`: «El juez existente analiza los casos pendientes si está configurado». T20 desactiva System 1, así que «0 peticiones» es lo que dicta el diseño. El defecto real, que la causa raíz ya apunta, es que nadie pasa `judge_calibrated`/`judged_cases`: el escalón `juez_calibrado` es inalcanzable, aunque el README da el juez por implementado | Media | 2 | Retitular: «El juez nunca produce evidencia `juez_calibrado`». Rehacer T20 con System 1 activado y afirmar que ninguna salida tiene `evidence_kind=juez_calibrado` | T20 nueva; §1 punto 8 corregido |
| P-4 | H-24, T22, §1 punto 7 | README §AI OS Core: «media de pass_rate ≥ 0,8 con ≥ 3 casos aplicables → CERTIFIED» y «revisión = nº de tiradas». En T22 quedan 3 casos con fila y media 1,0: la regla documentada se cumple al pie de la letra. El fallo se hereda de H-01 (los casos sin respuesta no tienen fila). El «esperado» sale de la finalidad del README, no de su regla | Media | 2, 6 | Declarar que H-24 es una consecuencia de la causa 1 de H-01 en Core. Quitar la `revision` del defecto (está documentada). En §1 añadir «con Core simulado» | Texto de H-24 y §1 |
| P-5 | §2.2 (inventario) | F11–F14 siguen «NO EJECUTADA», cuando §3.3, T20–T23 y el Core real dicen lo contrario. F7 y G06 siguen listando H-11 como FALLA | Media | 1 | Actualizar las filas F7, F11–F14 y G06 | Inventario coherente con §3.3 |
| P-6 | H-05 (impacto) | Dice «73 de 731 modelos… aparecen como despachables», pero `05_catalogo_barras.txt` da 28 despachables | Baja | 2 | «73 (28 despachables)» | Texto de H-05 |
| P-7 | §1, §3.2, §7 | «No verificado: … B-1…B-4», pero B-3 está descartado y B-4 confirmado. «C01–C08» omite C09. H-03 sigue con «(I)» en el recibo de Core, que ahora es E. «Prioridades» no menciona H-24, que sí está en P1 y en la valoración. Las filas R00/R01 no tienen cabecera de tabla y no se verán como tabla. En la línea 732 la «Ronda 3» está pegada a la anterior. §7 cita `arbitraje_ronda3.md` antes de que existiera | Baja | 7 | Corregirlo y resumir en §7 estas objeciones P | Lectura de §7 |
| P-8 | T18 | El docstring cita «tope de coste» como texto de `RunConfig.budget_usd`, que no tiene docstring. Lo de «exceso ≤ 1 invocación» sale de la implementación | Baja | 2 | Citar la fuente real (texto de la ventana) y marcar T18 como «comportamiento observado, coherente con el diseño» | Docstring de T18 |
| P-9 | H-23, 2.ª parte | Exigir `fixture://` es un supuesto. El README pide «procedencia», y «inventado» es un texto de procedencia | Baja | 2 | Pasar esa parte a mejora C. La 1.ª parte (contrato de `aggregate_pass`) resiste | H-23 |
| P-10 | `evidencias/06` | Hay 3 `GET /api/v1/credentials/broker` en el flujo `api_model_drift_20261118` sin atribuir al arnés ni a R01 | Baja | 6 | Atribuirlos o declararlos sin atribuir | `06` anotado |

## Resisten
- **H-21:** la intención está reconocida y la contradicción con el README es real. «Si Core cae, ninguna tirada arranca» debe marcarse como inferido o como pruebas propias.
- **H-23, 1.ª parte.**
- **H-25:** solo el tamaño mínimo.
- **H-26:** se puede reforzar con el docstring de `RunOutput.status` («`failed` si nada produjo salida») y con el comentario de `RunConfig` que evita una «tirada completed que no midió nada».
- **A01, A02, A05 y T21–T23** en cuanto a lo que ejecutan.

## Valoración
**(a) Auditoría:** reproducible y bien trazada. Todas las objeciones de la ronda 1 están resueltas. Antes de cerrarla hay que corregir P-1 (proceso y declaración de tokens), P-2, P-3 y P-5. Ninguna de esas correcciones cambia el veredicto sobre la app.

**(b) App: NO APROBADA está justificado.** Resisten H-01/H-02, H-04 y H-05, y H-24 como consecuencia de H-01 en Core. H-03 se mantiene en Alta.
