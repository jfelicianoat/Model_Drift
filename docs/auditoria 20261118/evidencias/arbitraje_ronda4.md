# Arbitraje independiente — ronda 4 (autorizada por el usuario) — 18-nov-2026

Alcance: solo lo que cambió después de la ronda 3.
Reejecución: `pytest "docs/auditoria 20261118/pruebas"` → **19 failed, 4 passed** (lo esperado).

## Comprobado y correcto
- **P-1, P-2, P-4…P-10 aplicadas.**
  - Desviación de R00/R01 declarada «sin autorización expresa».
  - Frase de credenciales corregida.
  - A03 en PASA con la nota de estilos sin uso.
  - Inventario F7/F11–F14 y G06 actualizados.
  - «28 despachables».
  - B-3/B-4 en «No verificado».
  - T18 sin fuente inventada.
  - Atribución en `06`.
- **Campos Corrección/Regresión de H-14…H-20, H-25 y H-26:** presentes y comprobables.
- **H-27/A05:** el árbol UIA de `10_uia_lector_pantalla.txt` (40 `Pane` sin nombre, `TkChild`) respalda el hallazgo. Separar gravedad (Media) de prioridad (P4) es razonable, y no propone cambiar de tecnología sin necesidad.
- **X01–X04:** las evidencias cuadran con lo que afirma la tabla.
  - En X02, `judge_pair` invierte el veredicto BA (`judge.py:306-309`), así que «consistente» está bien calculado.
  - El recuento de unas 45 invocaciones de tarea cuadra (5 + 10 + 10 + unas 20).
- **Borrado de las certificaciones en Core:** hay copia previa, filas exactas y comprobación por API (`06`, final). No puedo verificar la autorización del usuario más allá de lo que declara el informe.

## Objeciones

| Id | Afecta a | Evidencia | Gravedad | LISTÓN | Corrección | Comprobación |
|---|---|---|---|---|---|---|
| Q-1 | §1 punto 8 | Sigue diciendo «El juez LLM no interviene en ningún recorrido» (línea 51), pese a que la tabla P-3 afirma que está corregido | Media | 6 | «La evidencia del juez nunca llega a la comparación (H-22); el juez solo actúa dentro de System 1» | Texto de §1 |
| Q-2 | §1 «Calidad» (líneas 78-81) y §7 «Evaluación por separado» (898-903) | Dicen que System 1, juez, embeddings, tratamientos y lector de pantalla se cubren «con pruebas propias… no un uso real» y que contra el Broker solo hubo «un control negativo mínimo». Contradice X01–X05, E01–E02, A05 y §3.3 | Media | 6 | Reescribir las dos valoraciones con lo que de verdad queda parcial: no hay etiquetas humanas, no hay sesión real con Narrador, DPI sin probar y los fallos provocados solo en simulación | §1 y §7 coinciden con §3.3 |
| Q-3 | §7 (rondas y LISTÓN) | Línea 815-816: «no han tenido revisión independiente posterior». Línea 863: «No es una cuarta ronda… limitan a tres». Pero la fila 7 cita una «4.ª revisión… (ver «Ronda 4»)» que no existe, y la marca como «Cumple» por adelantado. La línea 819 repite el resultado de las pruebas. La fila 2 dice «26» hallazgos y hay 27 | Media | 7 | Añadir un apartado «Ronda 4» con estas objeciones Q, quitar las frases superadas y la duplicada, y poner 27 en la fila 2 | Lectura de §7 |
| Q-4 | H-22 y T20 | «Confirmado (E, análisis estático)»: un análisis estático es inspección. X03 no lo distingue en ejecución, porque con un juez sin calibrar no habría evidencia de todos modos. T20 corta cada llamada en el primer `)` (`texto.find(")")`), que falla si hay paréntesis anidados. Las 3 llamadas actuales (`cli.py:295`, `service.py:24` y `:31`) confirman la conclusión | Baja | 6 | Etiquetar H-22 como «Confirmado (I)», añadirlo a «Inspeccionado» y usar `ast` en T20 | Etiqueta y T20 con `ast` |
| Q-5 | E01 (`md-real`) | Se marca PASA un rechazo sin saber si el artefacto es incorrecto. `external_treatments.py:170` exige que el conjunto de métricas sea **exactamente** `RETRIEVAL_METRICS`. Puede ser un error de Local AI Lab o un consumidor demasiado estricto, y el mensaje no dice qué métricas sobran o faltan | Media | 2, 6 | Pasar E01-md-real a «no determinado» (riesgo B-6: contrato entre componentes), comparando las métricas del caso `atlas-owner` con `RETRIEVAL_METRICS`. Añadir a D o H-20 que el mensaje nombre la diferencia | Fila E01 y nuevo B-6 |
| Q-6 | B-5 y X05 | El «límite ~40 000 documentado por ChatyGPT y Athena» no tiene fuente en el proyecto ni en las evidencias (grep). «En la práctica la revisión semántica no aporta nada» generaliza a partir de **un** par | Baja | 2, 6 | Citar la fuente o retirar la cifra, y limitar la conclusión a «en la única prueba real» | Texto de B-5 |
| Q-7 | §7, línea 859 | Me atribuye haber dado por sólido A05 en la ronda 3, cuando entonces A05 era NO EJECUTADA. El resultado UIA es nuevo, y lo doy por bueno en esta ronda | Baja | 7 | Atribuir el visto bueno de A05/H-27 a la ronda 4 | §7 |

## Valoración
**(a) Calidad de la auditoría:** alta y reproducible, con desviaciones de proceso declaradas. No hay objeciones de peso sobre los hallazgos. Las objeciones son de coherencia del texto (Q-1 a Q-3, Q-7) y de evidencia insuficiente en dos puntos menores (Q-5 y Q-6). Con esas correcciones, la auditoría cumple el LISTÓN en el alcance declarado.

**(b) App: NO APROBADA está justificado.** H-01/H-02, H-03, H-04, H-05 y H-24 siguen en pie, y las pruebas reales no los contradicen.
