# Guard: evaluación con motor congelado

Script de medición sin corpus incluido. No modifica el motor, envía correos,
llama a proveedores IA ni acepta una base de producción. La conexión está
restringida en código a `guard-ciega-base/guard_ciega_qa`.

Los mensajes, el manifiesto con etiquetas, el constructor privado de casos C y
los diagnósticos deben permanecer en `datos-locales/guard-validacion/`, excluido
de Git. Los informes exportan únicamente IDs, etiquetas, exposición, puntajes,
niveles y códigos/pesos de señales; nunca `description` ni `evidence` del motor.

## Ejecución de esta medición

Se utilizó el Compose local
`outputs/p4-guard-20261117/validacion-ciega/compose.yml`, proyecto
`hooklight-pruebas`, imagen de aplicación instalada fijada por SHA-256 y una
base nueva restaurada de un respaldo preexistente. No se consultó SQL de LOCAL.
No ejecutar `prepare` sobre un manifiesto ya sellado: el script lo rechaza.

Fases, siempre con Docker Compose dentro del proyecto de pruebas:

```powershell
docker compose -p hooklight-pruebas -f outputs/p4-guard-20261117/validacion-ciega/compose.yml run --rm --name hooklight-prueba-guard-ciega-cerebro guard-ciega-cerebro prepare
docker compose -p hooklight-pruebas -f outputs/p4-guard-20261117/validacion-ciega/compose.yml run --rm --name hooklight-prueba-guard-ciega-cerebro guard-ciega-cerebro freeze-dependencies
docker compose -p hooklight-pruebas -f outputs/p4-guard-20261117/validacion-ciega/compose.yml run --rm --name hooklight-prueba-guard-ciega-cerebro guard-ciega-cerebro evaluate
docker compose -p hooklight-pruebas -f outputs/p4-guard-20261117/validacion-ciega/compose.yml run --rm --name hooklight-prueba-guard-ciega-cerebro guard-ciega-cerebro verify-contexts
docker compose -p hooklight-pruebas -f outputs/p4-guard-20261117/validacion-ciega/compose.yml run --rm --name hooklight-prueba-guard-ciega-cerebro guard-ciega-cerebro summary
```

`prepare` importa el generador, no el detector, y sella casos/etiquetas antes de
medir. El constructor privado C no se incluye en el commit: en esta medición
se usaron 40 llamadas offline al generador y variaciones editoriales, más 20
legítimos redactados. El protocolo y sus limitaciones están en el reporte.

`evaluate` comprueba los sellos antes de importar la función de análisis.
`normalize_request` adapta los enlaces DOM originales a los campos que ya
soporta la API; no modifica el manifiesto. Los 5 IDs sintéticos para paridad
se fijan antes de medir. Ningún mensaje A viaja por HTTP.

## Estadística

≥Medio = 25; ≥Alto = 50, los cortes del motor congelado. Las métricas excluyen
payloads ausentes pero los conservan como filas `no_evaluable`. Los intervalos
Wilson son nominales por caso; la dependencia entre plantillas/remitentes
limita su interpretación.

F1 usa la transformación monótona `2q/(1+q)` sobre el intervalo Wilson de
`q=TP/(TP+FP+FN)`. No se interpreta `2TP` como ensayos independientes.
Los denominadores nulos se informan como N/D, incluidos precisión sin alertas
y FPR en conjuntos sin legítimos.

La marca de exposición B es una exclusión conservadora por ausencia de bitácora;
no prueba que cada caso se haya utilizado en ajuste. Los A no marcados tampoco
tienen certificación independiente de ceguera. No usar el reporte como prueba
de eficacia general ni volver a ajustar el motor con estos casos y llamarlos
una nueva validación ciega.

Para verificar la aritmética sin bases ni datos:

```powershell
python -m unittest discover -s project/hooklight-ai/scripts/guard_validation -p test_statistics.py
```
