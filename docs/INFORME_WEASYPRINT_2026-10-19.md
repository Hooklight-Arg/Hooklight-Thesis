# Informe final: mockup aprobado, Jinja2 y WeasyPrint

Se reemplazó el render manual del informe por Jinja2 → HTML/CSS → WeasyPrint.
La plantilla conserva la estructura, clases, colores navy/naranja, portada,
tarjetas, embudo, segmentos, recomendaciones, planes, catálogo, timeline y anexos
del archivo aprobado `hooklight-informe-mockup.html`. La nota amarilla no forma
parte de la plantilla. El archivo original de Downloads no se modifica.

## Integración

- Mismo POST `/v1/campaigns/{campaign_id}/final-report`, firma pública,
  `application/pdf`, nombre de descarga, permisos y requisito de cierre.
- Se conserva `load_campaign_final_report`, su lectura tenant bajo RLS,
  transacción de solo lectura y aislamiento REPEATABLE READ. Se agregan a esa
  proyección el identificador de autorización, plazo de retención y ejemplos de
  contenido efectivamente enviado, filtrados antes de entrar a la plantilla.
- La salida para la autoridad también usa el mismo HTML y motor. El número de
  autorización es institucional y se muestra; no se exportan destinatarios,
  nombres internos de campañas/correos ni notas libres.
- `final_report.py` construye la proyección; `client_report.py` prepara el contexto,
  renderiza Jinja2 y llama a `HTML(string=...).write_pdf()`.
- La plantilla está en `api/app/report_templates/final_report.html`. Su CSS base
  se extrajo del mockup. `final_report_print.css` adapta la impresión y evita
  problemas de tamaño/fragmentación con flex y tarjetas de planes. La extracción
  y conversión manual de nodos HTML mediante ReportLab se retiró.
- ReportLab permanece como dependencia para otros documentos institucionales;
  no interviene en la creación de este informe.

## Dependencias

`WeasyPrint==70.0` y `Jinja2==3.1.6`. La imagen instala
`libpango-1.0-0`, `libpangoft2-1.0-0`, `libharfbuzz-subset0` y
`fonts-dejavu-core`, conforme a la [documentación oficial de instalación](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html).
No se requieren fuentes ni imágenes de red. La nueva `.dockerignore` excluye
entornos virtuales, cachés y archivos de entorno de la construcción.

Se construyó la imagen LOCAL de verificación `hooklight-report-qa:20261019` con
estos paquetes y el código final. Esto no reemplaza ni reinicia el contenedor
activo de la aplicación.

## Datos y criterios

- Risk Score: consolida los conteos de la vista `human_risk_score` y aplica una
  sola vez su fórmula a nivel campaña: apertura × 25 + clic × 55 + dificultad.
  No promedia scores redondeados por área. Bandas: 0–25 bajo, 26–50 medio,
  51–75 alto, 76–100 crítico. Sin denominador válido se omite el índice.
- Tasas y embudo usan las poblaciones/ventanas canónicas cuando existen. No se
  sustituye un denominador ausente por uno histórico. El embudo cuenta
  destinatarios, no envíos repetidos.
- Rebote: direcciones distintas con rebote, sin sumar eventos repetidos. Conserva
  el denominador histórico disponible y lo explica en «Cómo leer estos números».
- Reacción: reutiliza `campaign_reaction_metrics`. Se omite el bloque con menos
  de cinco destinatarios individuales con clic, incluso ante un estado de entrada
  incoherente. El contexto conserva el estado `insufficient_sample`. La mediana
  usa la primera apertura y primer clic de cada destinatario; la apertura puede
  inferirse del clic y producir 0 s. La primera hora incluye el minuto 60 y se
  omite si falta un envío anterior válido. No se crean valores de tiempo desde
  el mockup ni un indicador de actividad fuera del horario laboral.
- Segmentos: vistas `anonymized_area_metrics` y `anonymized_age_metrics`, con
  cantidad de personas, exclusión de grupos vacíos/desconocidos y etiqueta
  textual «peor», incluidos empates. Se usa «rango de edad».
- El impacto describe clics y exposición potencial. Un clic no acredita que se
  hayan entregado credenciales; una casilla compartida no se presenta como persona.
- No queda benchmark externo del sector. La comparación es con el propio índice
  y una nueva medición propuesta, con fecha y autorización a confirmar.
- Planes del roadmap: Diagnóstico, Detector IA y Plan integral. Duración,
  modalidad y precio se confirman con la organización. Outlook, botón de reporte
  y alertas se identifican como roadmap. Guard actual es análisis a pedido en
  Gmail, después de la simulación, y guarda huella, no contenido.
- El plan de 90 días es una propuesta; no programa acciones. La CTA invita a
  coordinar con el equipo responsable y no inventa un enlace de agenda.
- Retención: usa `data_retention_days` de la autorización exacta, sin fijar un
  plazo falso. Con 90 días registrados muestra 90; con otro plazo muestra ese
  plazo, y si falta se remite a la autorización. Se informan las condiciones de
  anonimización y el límite sobre archivos ya exportados.

## Correo señuelo y privacidad

`report_email_projection.py` consulta solo entregas `sent` con atribución completa
y unidad ejecutada `sent`. La revisión surge de la atribución de la entrega, no
de la revisión actual. Verifica las huellas del artefacto y payload ejecutado,
y que ambos contenidos coincidan. La evidencia alterada/anonimizada o no
acreditada se omite; no se reconstruye ni se presenta como enviada.

Antes de renderizar se reemplazan nombres/correos registrados, identificadores
y números personales. Los enlaces se reducen al dominio sin ruta ni parámetros;
no son clicables. No se embeben HTML original, scripts, píxeles, imágenes ni
archivos del correo. Se presentan textos reales filtrados y señales ya
registradas (`signal_codes`, `risk_signals`, adaptaciones recreadas). La ausencia
de señales registradas no se sustituye por señales inventadas. Ejemplos iguales
después del filtro se deduplican.

Jinja2 usa autoescape y StrictUndefined. El motor bloquea todas las cargas por
URL, incluidos archivos locales. Los anexos usan campos públicos explícitos;
las etiquetas por correo/revisión se numeran sin nombres internos.

## Validación LOCAL

Resultado final: **105 pruebas aprobadas, sin pruebas omitidas** en la selección
del informe y sus integraciones. Permanecen dos advertencias de deprecación de
dependencias preexistentes, ajenas al nuevo render del informe.

Pruebas del informe, endpoint, notificaciones, métricas y consultas SQL ejecutadas
con WeasyPrint real y PostgreSQL 15 descartable. Se validan también los trece
casos SQL de reacción que antes quedaban omitidos: muestra, inferencia de
aperturas, duplicados, primer envío, minuto 60, tiempos faltantes, exclusión de
casillas compartidas y aislamiento de organizaciones.

Desde la raíz del repositorio, en un runtime con las dependencias instaladas:

```powershell
python -m pytest project/hooklight-ai/api/tests/test_client_report.py project/hooklight-ai/api/tests/test_report_reads_pg.py project/hooklight-ai/api/tests/test_campaign_metrics.py project/hooklight-ai/api/tests/test_authority_notifications.py project/hooklight-ai/api/tests/test_reaction_metrics.py project/hooklight-ai/api/tests/test_api.py::test_final_report_endpoint_returns_pdf_after_results_close -q
python project/hooklight-ai/scripts/validate_final_report_weasyprint.py output/pdf/weasyprint-20261019
node project/hooklight-ai/api/tests/client_report_ui.cjs output/pdf/weasyprint-20261019/hooklight-informe-qa-completo.html tmp/report-weasyprint/browser
```

Para pruebas SQL se exigen los switches `HOOKLIGHT_REPORT_TEST_POSTGRES=1` y
`HOOKLIGHT_REACTION_TEST_POSTGRES=1`, y un `HOOKLIGHT_DATABASE_URL` de un servidor
descartable. La validación usó contenedores sin red externa y no conectó la base
de negocio. Los tests de consultas crean tablas temporales; los de reacción
crean y eliminan su propia base de pruebas.

Muestras sintéticas: sin interacciones, cuatro personas con clic, seis personas
con clic y 25 segmentos. Se revisan HTML, metadatos de productor WeasyPrint,
ausencia de ejemplos fijos del mockup, presencia de los últimos segmentos y
páginas con contenido. Los PDF se renderizan con Poppler para inspección visual.
Playwright verifica HTML en 1440 y 390 px, sin desbordes ni errores de página.

Estas muestras son evidencia de presentación, no resultados de una empresa real.
La aceptación visual final puede revisarse abriendo el HTML y el PDF completo.
