# Contenido de defensa v2

Lote: `defense-seed-20261118-v2`. Reemplaza el contenido vigente de las 25 campañas de v1; conserva organizaciones, participantes, estados, ventanas y resultados. Es un historial **sintético**, sin transporte ni llamadas a proveedores. La autorización de F3 permite preparar y probar el candidato; la instalación en LOCAL corresponde a otro pedido.

## Alcance

- 25 pretextos originales relacionados con el rubro y el objetivo de cada campaña. Las mediciones baseline/mejora de la clínica conservan dificultad media y un pretexto comparable de acceso.
- Generador OFFLINE actual, composición editorial mediante el renderer tipado actual y validación actual de contenido, HTML seguro y contexto autorizado por destinatario. No se cambian reglas, pesos ni umbrales.
- Se completan los cuatro borradores vacíos. Los borradores y contenidos pendientes de revisión conservan su estado; no reciben una aprobación ni una selección ficticia para ejecutarlos.
- Se agrega revisión, selección, agenda y atribución inmutable a las entregas históricas existentes. No se crean entregas ni eventos. Las unidades son terminales (`sent`/`failed`), identificadas como sintéticas; las entregas `planned` no reciben unidades ejecutables. La configuración sintética es incompatible con el despacho del producto.
- Se conservan las revisiones v1 inmutables como historia. El contenido vigente corresponde a la revisión nueva.

## Aplicar y revertir

No necesita migración 101. Se usa `project/hooklight-ai/scripts/defense_seed/upgrade_v2.py` con las dependencias de la API y `PYTHONPATH` que incluya `api` y `scripts/defense_seed`.

```text
python upgrade_v2.py apply --state /ruta/operativa/estado-reversion.json
python upgrade_v2.py rollback --state /ruta/operativa/estado-reversion.json
```

El destino predeterminado se restringe al QA F3. El clon debe llevar el comentario `Hooklight F3 isolated disposable clone 20261118`. LOCAL requiere además `--install-local-approved`, con una instalación explícitamente autorizada y los respaldos establecidos en AGENTS.md. Ese argumento no concede autorización por sí mismo.

El archivo de reversión contiene los snapshots exactos anterior/posterior y debe conservarse fuera de Git junto al respaldo operativo. Su SHA-256 queda registrado en la auditoría. El rollback rechaza archivos alterados y deriva de filas; no se aplica sobre una campaña editada después. Una nueva aplicación después de revertir usa **otro archivo** de estado.

El importador trabaja en una transacción y exige conexión directa de superusuario. Los triggers de admisión histórica se envuelven transitoriamente con un permiso de fila exacta en `pg_temp`; cada sentencia reemplaza el permiso anterior. Antes del commit se restauran y verifican sus definiciones originales. No se deshabilitan triggers, FKs, CHECKs o RLS; no queda una capacidad de mantenimiento accesible al runtime. Cualquier error revierte datos y DDL juntos. Este mecanismo existe para importar el historial sintético y no permite enviar correo.

La configuración real se fija durante la transacción mediante una lectura protegida por un lock de tabla. Esto evita abrir miles de backends PostgreSQL nativos sin reemplazar las reglas del producto. Las campañas cerradas usan un adaptador de contexto histórico con sus datos autorizados; no se reabren para superar las barreras de generación del flujo operativo.

## Marca actual y verificación

v1 permanece en la auditoría. La versión actual es el último recibo cuyo `resource_type='defense_seed'` y `resource_id='defense-seed-20261118-v2'`: `details.state='applied'` indica v2; `rolled_back` indica retorno a v1. Los recibos son aditivos y sus `source_key` respetan el índice único existente.

```text
python verify_v2.py --check /ruta/huellas-contenido-v2.json
```

El verificador es de solo lectura y comprueba 25 huellas SHA-256. Incluye la fila completa de campaña, contenido vigente, destinatarios, revisión, revisión humana sintética, selección, agenda y atribución. Excluye fechas administrativas nuevas y firmas HMAC de transporte, que varían entre QA e instalación. Las fechas y estados originales de campaña y entrega sí están incluidos. Las métricas tienen su comparación separada; una huella de contenido no la sustituye.

## Particularidad del validador actual

El barrido de marcas incluye el HTML completo y reconoce `<meta>` y `max-width` como las marcas Meta y Max. La composición v2 omite esas dos decoraciones opcionales, conserva el HTML fluido y pasa la regla vigente sin modificar el validador. La normalización queda declarada en la metadata.

## QA

Arnés y reporte: `outputs/arreglos-qa1-F3-20261118/`. Incluye Compose exclusivo de pruebas y un entorno PostgreSQL 15 nativo descartable para cuando Docker no admite nuevos procesos. Este último usa únicamente `127.0.0.1:25483`, base `hooklight_f3`, datos bajo esa carpeta y ningún servicio Windows registrado.

```text
ejecutar_nativo.ps1 before
ejecutar_nativo.ps1 exercise
ejecutar_nativo.ps1 tests
```

El arnés verifica idempotencia, rollback exacto, reaplicación, cifras y fuentes de las métricas, los nueve proyectores de informe cerrado y todos los artefactos vigentes. La evidencia de impresión en el QA nativo usa Chromium sobre el HTML real del producto; no acredita la ejecución del motor WeasyPrint de la API.
