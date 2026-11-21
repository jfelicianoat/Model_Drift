# Revisión final independiente — Model_Drift 0.5.0 (19-nov-2026)

## Ejecutado
Con `AI_OS_CONNECT_DIR` vacío y siempre con el Broker simulado.
- `pytest tests` → **459 pasan**. `ruff` y `mypy` limpios.
- Mis sondas de la revisión anterior:
  - Cancelar en la 1.ª espera → `aborted`, 0 fallidas y sin `CANCELLED` en `errors`.
  - Cancelar a mitad de la candidata → la comparación sale `indeterminado` (antes `blocked`).
  - 1 caso medible + 7 «no aplica» → `pass` con la nota «Solo 1 de 8 casos son medibles…».
- Sesión guionizada de `interactivo` (37 respuestas): catálogo, número no válido, lanzar dos tiradas con confirmación, lista, detalle, comparar (Bloqueado por `pass_rate`, correcto), reanudar una tirada cancelada (pasa a `completed`), reanudar una inexistente, opción inexistente, Intro vacío y fin de entrada. Nunca salió del menú salvo con 0 o EOF.

## R-1…R-8: resueltas
| R | Comprobación |
|---|---|
| R-1 | `_invocar` trata `CANCELLED` como no-invocación (`runner/ejecucion.py:356-360`). Mis sondas lo confirman y `test_r1_*` cubre el caso real (cancelar durante la espera) |
| R-2 | `authorize_run` al reanudar (`:183-185`); sin recibo `accepted` repetido; `test_r2_*` |
| R-3 | `budget_usd` en el manifiesto; CLI y ventana lo usan; `test_reanudar_respeta_el_presupuesto_original` |
| R-4 | 0 medibles → `indeterminado`; nota si los «no aplica» superan a los medibles (verificado) |
| R-5 | Aviso en la comparación para tiradas < 0.5.0 (`comparador.py:338-346`); la certificación filtra por `execution_success_rate` (`ai_os_core.py:160-164`) |
| R-6 | Las 4 pruebas `test_r6_*` existen y prueban lo que dicen |
| R-7 | Criterio por caso, borrado dentro de `with self.db.connection` y `test_r7_*` |
| R-8 | `_compacto` en la entrada de System 1 y aviso de fallback total; `test_r8_*` |

## Hallazgos (ninguno de peso)

| Id | Evidencia | Gravedad | Corrección | Comprobación |
|---|---|---|---|---|
| F-1 | **Una tirada cortada por presupuesto no se puede terminar.** R-3 reutiliza el tope original, pero `reanudar` no tiene `--presupuesto` (`cli.py:566-568`) y la ventana tampoco lo pide. Al reanudar se para de nuevo en el acto (lo muestra la propia `test_reanudar_respeta_el_presupuesto_original`) | Baja | `reanudar --presupuesto X` (y el campo en la ventana) para subir el tope de forma explícita | Reanudar con un tope mayor termina la tirada |
| F-2 | **`interactivo`: carga para el usuario de lector de pantalla.** (a) Para detalle, comparar y reanudar hay que teclear identificadores de 27 caracteres (`run-20261119-020603-c92b8f`): no se puede elegir por número de la lista. (b) La confirmación de lanzar solo dice «con N repeticiones»: no dice cuántas invocaciones habrá, aunque `relations_dir` (por defecto `relaciones/`) multiplica por las variantes; la ventana sí lo estima (E-2). (c) Un número no válido muestra «invalid literal for int() with base 10: 'cinco'», en inglés. (d) Reanudar pide confirmación antes de comprobar que la tirada existe | Baja | (a) Ofrecer las últimas tiradas numeradas y aceptar el número. (b) Reutilizar `invocaciones_previstas`. (c) Mensaje en español. (d) Validar antes de confirmar | Repetir la sesión guionizada |
| F-3 | **Interactivo y ventana reanudan con `relations_dir`, no con las relaciones de la tirada.** Una tirada lanzada por la CLI sin `--relaciones` no se puede reanudar desde ellas: falla con «los instrumentos cambiaron». El error es claro, pero el recorrido no se completa | Baja | Tomar las relaciones del manifiesto (`instruments` `mr:*`), o preguntar la ruta en interactivo | Reanudar desde interactivo una tirada de la CLI sin relaciones |
| F-4 | **En interactivo, la única forma de parar una tirada es Ctrl+C,** y eso sale del programa. La tirada queda `interrupted` y se puede reanudar, así que no se pierde nada; pero el README no lo dice | Baja | Una línea en el README («Ctrl+C para la tirada y sale; se reanuda con la opción 6») | README |
| F-5 | **Cifras de CORRECCIONES desfasadas:** dice 457 pruebas (hay 459) y 33 de regresión de la auditoría (hay 39) | Baja | Actualizar las cifras | `pytest` y `grep -c "^def test_"` |

No he podido comprobar contra el Broker real que la entrada compacta de R-8 cabe en el límite de Laya: depende del Broker.

## Valoración
Las ocho correcciones de la revisión anterior están implementadas y sus pruebas demuestran el caso que importa. No veo defectos nuevos de peso en cancelación, reanudar, notas, veredicto con 0 medibles, aviso pre-0.5.0, filtro de certificación ni carga de System 1. El modo `interactivo` cubre los seis recorridos prometidos, en texto plano y con una pregunta por línea, y sobrevive a errores. Lo que queda (F-1…F-5) es de usabilidad o documentación, y nada impide dar por buena la versión 0.5.0.
