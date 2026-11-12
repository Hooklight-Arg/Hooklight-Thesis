# Informe final para el cliente: sin anexos técnicos

Este ajuste reemplaza el tratamiento de anexos del pulido visual anterior.

- El HTML del cliente ya no incluye Anexo A, Anexo B ni sus enlaces del índice.
  Tampoco aparecen como marcadores del PDF. Se omiten casos, fuentes individuales,
  huellas y tablas por correo/revisión, aunque haya evidencia y métricas disponibles.
- Junto al correo de ejemplo aparece una sola nota breve. Si todas las referencias
  verificadas corresponden a casos documentados, con fuentes y neutralización,
  se utiliza el texto solicitado: «Los correos se basaron en casos de phishing
  reales documentados y se neutralizaron las partes peligrosas. Metodología y
  fuentes disponibles a pedido.»
- Si el ejercicio utilizó escenarios genéricos o una combinación, la nota lo
  aclara. Sin respaldo suficiente, solo indica que la metodología está disponible
  a pedido. No se presenta un escenario genérico como caso real documentado.
  La nota no se muestra si no hay un ejemplo de correo acreditado.
- Se conserva Cómo leer el informe y glosario: fondo claro, puntos cortos y
  términos alineados con sus definiciones. Todas las páginas mantienen folio físico.

La evidencia interna se conserva. No se modifican consultas, cálculos, selección
del correo, datos ni autorizaciones. El contexto de presentación ya no entrega
los objetos de los anexos al template.

## Verificación LOCAL

- WeasyPrint 70.0: cuatro muestras sintéticas sin acceso a red ni base de datos.
  Completa, sin interacciones y menos de cinco clicks: 7 páginas; 25 segmentos:
  8 páginas. La muestra completa tenía 8 páginas antes de este ajuste.
- 113 pruebas aprobadas; 13 PostgreSQL omitidas. Dos advertencias existentes de
  dependencias. Las pruebas comprueban el texto exacto de garantía cuando existe
  respaldo documentado, su aparición única y la ausencia de evidencia técnica
  en HTML, texto PDF, índice y marcadores.
- Render Poppler de las siete páginas y revisión visual, especialmente la nota
  junto al ejemplo y el glosario. Sin recortes ni superposiciones observados.
- Playwright/Edge a 1440 y 390 px: sin desbordes ni errores.
- SHA-256 sin cambios para `final_report.py`, `report_email_projection.py`,
  `report_charts.py` y `report_queries/click_timeline.sql` frente al baseline del
  pulido visual anterior.

Salida: `output/pdf/informe-final-20261020/hooklight-informe-qa-completo.pdf`.
Son datos sintéticos de QA. No se actualizó ni reinició la aplicación activa;
no se realizaron envíos ni cambios de modo.
