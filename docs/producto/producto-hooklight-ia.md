# Hooklight IA - Tesis y producto vendible

## Concepto final

Hooklight se presenta como una plataforma integral de reduccion del riesgo humano frente al phishing.

No se limita a enviar simulaciones. El sistema:

- diagnostica el nivel de exposicion;
- genera campanas personalizadas con IA;
- mide comportamiento;
- educa con capacitacion adaptativa;
- detecta correos sospechosos;
- reporta resultados ejecutivos;
- deja base para extensiones Gmail y Outlook.

## Estado actual del proyecto

Hooklight ya cuenta con:

- n8n para orquestar campanas.
- Mailgun para envio de correos.
- PostgreSQL para registrar eventos.
- Webhook de apertura.
- Webhook de clic.
- Landing educativa posterior al clic.
- Grafana para dashboard.
- SQL de metricas, consultas y vistas.
- Documentacion de arquitectura y flujo.

## Funcionalidades agregadas o planificadas

### 1. Panel multi-empresa

Permite separar datos por organizacion:

```text
Empresa A
  - participantes
  - campanas
  - eventos
  - reportes

Empresa B
  - participantes
  - campanas
  - eventos
  - reportes
```

Esto evita mezclar datos y vuelve el sistema vendible a multiples clientes.

### 2. Autorizacion institucional

El consentimiento deja de ser individual. La autorizacion la firma una autoridad responsable de la organizacion:

- dueno;
- gerente;
- director;
- responsable de IT;
- responsable de RRHH o compliance.

La autoridad tambien carga los empleados o participantes incluidos en la simulacion.

### 3. Generacion IA por participante

Hooklight IA genera un correo simulado personalizado usando:

- nombre de empresa;
- rubro;
- pais/provincia;
- area del empleado;
- rol del empleado;
- objetivo de campana;
- dificultad.

Ejemplo:

```text
Empresa: Clinica San Martin
Rubro: salud
Participante: Ana Gomez
Area: Recepcion
Rol: Gestion de turnos

Resultado:
Correo simulado sobre una revision pendiente en agenda de turnos.
```

### 4. Validacion etica automatica

La IA no envia directamente. Primero se valida que el contenido no incluya:

- pedido de contrasenas reales;
- tokens reales;
- tarjetas o datos bancarios;
- DNI/documentacion sensible;
- malware o adjuntos peligrosos;
- marcas reales no autorizadas;
- presion psicologica extrema.

### 5. Aprobacion por lote

Para no atrasar la operacion, el administrador no revisa correo por correo.

Flujo recomendado:

```text
IA genera todos los correos
        |
Validador automatico revisa
        |
Sistema agrupa resultados
        |
Admin recibe resumen
        |
Aprueba todo / revisa excepciones / rechaza
```

La aprobacion humana existe para control etico, pero se diseña para ser rapida.

### 6. Detector IA de correos maliciosos

Hooklight IA tambien analiza correos sospechosos reales:

- remitente;
- dominio;
- asunto;
- cuerpo;
- enlaces;
- adjuntos;
- urgencia;
- solicitud de datos sensibles;
- URLs acortadas;
- URLs sin HTTPS;
- dominios sospechosos.

Devuelve:

```text
Nivel de riesgo: Bajo / Medio / Alto / Critico
Motivos detectados
Accion sugerida
Consejos preventivos
```

### 7. Hooklight Risk Score

Indice propio para medir exposicion humana:

```text
0-25: riesgo bajo
26-50: riesgo medio
51-75: riesgo alto
76-100: riesgo critico
```

Se calcula usando:

- tasa de apertura;
- tasa de clic;
- dificultad de campana;
- area;
- campana;
- evolucion en el tiempo.

### 8. Capacitacion adaptativa

La capacitacion se recomienda segun el error observado.

Ejemplos:

- Si cae por urgencia: modulo de presion temporal.
- Si cae por enlace: modulo de verificacion de URLs.
- Si cae por suplantacion: modulo de validacion de remitentes.

### 9. Reporte ejecutivo

El producto debe generar reportes para la organizacion:

- resumen del diagnostico;
- participantes incluidos;
- tasa de apertura;
- tasa de clic;
- areas mas expuestas;
- Hooklight Risk Score;
- recomendaciones;
- plan sugerido.

El reporte ejecutivo debe ser anonimizado por defecto. Esto significa que la primera vista muestra resultados agregados por area, campana o grupo, sin exponer nombres individuales.

Ejemplo:

```text
Administracion
- 20 participantes
- 12 aperturas
- 4 clics
```

Si la organizacion necesita identificar personas para capacitacion personalizada, el sistema permite acceso individual controlado:

```text
1. Usuario autorizado solicita ver detalle.
2. Indica motivo.
3. El sistema registra quien accedio, cuando y para que.
4. El acceso queda auditado.
```

Esta decision refuerza el enfoque etico: privacidad por defecto, trazabilidad cuando se consulta informacion sensible y uso orientado a capacitacion, no a sancion.

### 10. Extension Gmail/Outlook

Objetivo comercial futuro:

```text
Usuario abre correo
        |
Extension Hooklight IA analiza
        |
Muestra alerta dentro de Gmail/Outlook
```

Esto convierte Hooklight en defensa diaria, no solo en simulacion periodica.

## MVP realista para tesis

Incluido en tesis:

- simulacion actual Hooklight;
- SQL multi-empresa;
- autorizacion institucional;
- Hooklight IA API;
- generador IA con fallback;
- detector defensivo basico;
- validacion etica;
- guia de integracion n8n;
- Hooklight Risk Score;
- roadmap Gmail/Outlook.

Futuro comercial:

- panel completo multi-tenant;
- aprobacion por email con botones;
- extension Gmail;
- add-in Outlook;
- reportes PDF automaticos;
- pagos/licencias;
- despliegue SaaS.
