# Participants Dataset Source

## Descripcion

El archivo `participants.csv` o la hoja de Google Sheets funcionan como fuente dinamica de participantes para las campanas de phishing simuladas.

## Fuente de datos actual

Google Sheets:
https://docs.google.com/spreadsheets/d/19wAEFFFoNADMuCgV8_am2Dr7Gcchw7A0lb9xzJEiWEo/edit?usp=sharing

Exportacion CSV directa:
https://docs.google.com/spreadsheets/d/19wAEFFFoNADMuCgV8_am2Dr7Gcchw7A0lb9xzJEiWEo/export?format=csv

## Uso actual

El flujo original de n8n consume esta fuente para:

- leer participantes;
- validar consentimiento individual;
- enviar campanas;
- registrar eventos.

## Estructura actual del MVP original

| Campo | Tipo | Descripcion |
|---|---|---|
| name | string | Nombre del participante |
| email | string | Correo electronico |
| consent | boolean | Consentimiento individual usado por el flujo original |

## Estructura recomendada para Hooklight IA

El nuevo enfoque reemplaza el consentimiento individual por autorizacion institucional. La autoridad carga los participantes y define el alcance general de la simulacion.

### Datos de organizacion y autoridad

| Campo | Tipo | Descripcion |
|---|---|---|
| organization_name | string | Nombre de la empresa o institucion |
| organization_industry | string | Rubro o sector |
| organization_domain | string | Dominio corporativo |
| authority_first_name | string | Nombre de la autoridad |
| authority_last_name | string | Apellido de la autoridad |
| authority_role | string | Cargo de la autoridad |
| authority_email | string | Email corporativo de la autoridad |
| authorization_confirmed | boolean | Confirma autorizacion institucional |
| allowed_start_date | date | Fecha inicial permitida para la prueba |
| allowed_end_date | date | Fecha final permitida para la prueba |
| authorized_brand_names | string | Marcas o sistemas internos autorizados, separados por coma |
| notes | string | Restricciones o aclaraciones de alcance |

### Datos de campana

| Campo | Tipo | Descripcion |
|---|---|---|
| campaign_id | string | Identificador de campana |
| campaign_goal | string | Riesgo o comportamiento que se busca medir |

### Datos de participantes

| Campo | Tipo | Descripcion |
|---|---|---|
| first_name | string | Nombre del participante |
| last_name | string | Apellido del participante |
| email | string | Email corporativo |
| area | string | Area de trabajo |
| role | string | Rol o tarea principal |
| age_range | string | Rango etario opcional |
| province | string | Provincia |
| department | string | Departamento o localidad |

### Configuracion interna del sistema

Estos valores no tienen que cargarse manualmente por cada autoridad, salvo que Hooklight decida exponerlos en una version avanzada.

| Campo | Valor recomendado | Descripcion |
|---|---|---|
| difficulty | media | Dificultad interna de la campana |
| training_landing_enabled | true | Muestra capacitacion luego del clic |
| anonymized_reporting | true | Reporte agregado/anonimizado por defecto |
| individual_detail_allowed | false | Permite ver nombres solo si la organizacion lo autoriza |
| individual_detail_requires_reason | true | Exige registrar motivo para ver detalle individual |
| data_retention_days | 90 | Dias de conservacion de datos identificables |

## Nota tecnica

El sistema puede consumir directamente el Google Sheet mediante el nodo de Google Sheets en n8n o mediante exportacion CSV.
