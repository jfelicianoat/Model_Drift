# B-5 · System 1 (Nimble) rechaza todos los juicios — diagnóstico para el PC IA

Afecta a Model_Drift (revisión semántica en sombra) y a cualquier cliente de `POST /api/v1/system1/judge`
(ChatyGPT, Athena, Agora). El arreglo está en el Broker/LARM del PC IA (192.168.1.52): su código no está en
el equipo de desarrollo, así que desde Model_Drift solo se ha podido diagnosticar y amortiguar.

## Lo comprobado (19-nov-2026, Broker 2.12)

Evidencia: `evidencias/13_system1_metricas_broker.txt`.

1. `GET /api/v1/system1/metrics`: todos los intentos con `provider: ollama_system1`, `model: nimble:latest`
   terminan con `reason_code: MODEL_CAPABILITY_MISMATCH` y latencia ~0,04 ms. Es un rechazo previo,
   sin llegar a invocar el modelo.
2. Pasa igual con `decision_type: binary` y con `choice`, y también **fijando** `target:
   {"provider": "ollama_system1", "model": "nimble:latest"}` (`accepted: false`).
3. Al caer al siguiente proveedor, `laya_mcp/multilingual` acepta entradas mínimas, pero clasificó como
   `regression_candidate` dos frases equivalentes. Con una entrada de ~900 caracteres responde
   `INPUT_TOO_LARGE`.

Según `docs/Client_API.md` (§ errores de System 1), `MODEL_CAPABILITY_MISMATCH` significa: «La variante no
anuncia la capacidad pedida, no habla un protocolo que el broker sepa usar o se sirvió con otro backend».

## Qué revisar en el PC IA

1. En LARM, la variante de `nimble:latest`: ¿anuncia la capacidad `decision`? ¿Con qué runtime y backend
   está registrada ahora mismo? (Un cambio reciente de backend o de registro encaja con el síntoma.)
2. En el Broker, el catálogo que ve System 1 para `ollama_system1`: ¿Nimble aparece con capacidades vacías
   o con otro backend?
3. Tras corregirlo, comprobar con un juicio mínimo (con el token admin):

   ```http
   POST /api/v1/system1/judge
   {"use_case": "model_drift_semantic", "decision_type": "binary", "threshold_profile": "default",
    "cloud_allowed": false, "instructions": "¿La candidata dice lo mismo que la base?",
    "input": {"baseline_output": "a", "candidate_output": "a"},
    "target": {"provider": "ollama_system1", "model": "nimble:latest"}}
   ```

   Esperado: `accepted: true` y ningún intento con `MODEL_CAPABILITY_MISMATCH`.
4. Revisar también el límite de entrada de Laya: con ~900 caracteres no sirve como reserva de juicios
   semánticos entre dos respuestas.

## Lo que ya hace Model_Drift 0.5.0

- La revisión System 1 va en sombra por defecto y nunca cambia el veredicto.
- Un fallback se registra y el resumen avisa: «System 1 no aportó ningún juicio (N/N pares en fallback: …)».
- Envía la entrada mínima (sin campos vacíos) para no agravar el `INPUT_TOO_LARGE` de la reserva.
- Para repetir la prueba desde aquí: `docs/auditoria 20261118/pruebas/real_system1_salidas_distintas.py`.
