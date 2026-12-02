# Guía de evaluadores

## Acceso en el servidor

Sitio previsto: [Hooklight](https://hooklight.org). Operador previsto: [Panel operativo](https://api.hooklight.org/operator/).

Estado al 2 de diciembre de 2026: **en despliegue**. Las verificaciones de la candidata en QA no acreditan que esos servicios ya estén instalados. El ingreso del operador de producción usa Google y requiere que la cuenta tenga el rol y el alcance correspondientes. No se publican contraseñas de cuentas locales en Internet.

## Evaluación local segura

El entorno de evaluación utiliza cuentas ficticias, API, sitio, PostgreSQL y Mailpit propios. Todos los contenedores nuevos pertenecen a `hooklight-pruebas`. Los mensajes capturados en Mailpit no salen a Internet.

Requisitos: Git, Docker Desktop con contenedores Linux y PowerShell 7 (`pwsh`). Desde una terminal:

```powershell
git clone https://github.com/Hooklight-Arg/Hooklight-Thesis.git Hooklight-Thesis
cd Hooklight-Thesis
pwsh -NoProfile -File e2e/instalar-evaluador.ps1
```

Abrí [el sitio local](http://127.0.0.1:19471/), [el panel](http://127.0.0.1:19471/operator/) y [Mailpit](http://127.0.0.1:19472/). El instalador construye la candidata desde el código del clon, aplica las migraciones hasta 116 y genera secretos y claves nuevas. La guía privada de las 14 cuentas queda en `outputs/evaluador-local/estado/cuentas/`. No copiar `.env`, `secrets/`, `outputs/` ni datos de otra instalación. Esta instalación crea datos ficticios reproducibles; no incluye el historial privado de las 25 campañas de defensa.

```powershell
# Suite Python + interfaz Node; las pruebas específicas de PostgreSQL usan el Compose E2E.
pwsh -NoProfile -File e2e/instalar-evaluador.ps1 -Accion pruebas
# Backup verificado y restauración en otra base del mismo kit aislado (una vez).
pwsh -NoProfile -File e2e/instalar-evaluador.ps1 -Accion restauracion
# Detener exclusivamente los servicios de este kit, conservando sus datos.
pwsh -NoProfile -File e2e/instalar-evaluador.ps1 -Accion detener
```

La primera instalación y su restauración a 116 están verificadas. El ensayo desde clon Git limpio se registra por separado en la evidencia de entrega. No se usa `compose down`, `prune` ni `--remove-orphans`. Si falla un paso, se conserva el kit para diagnóstico; no reinicies la instalación sobre la misma base a ciegas.

## Qué observar

- Registro, verificación y recuperación; planes y límites de productos.
- Diferencias entre administrador, gestor, aprobador y analista; aislamiento de empresas y carteras Partner por API.
- Creación de una solicitud ficticia, revisión, preparación de campaña, generación, aprobación por otro puesto y agenda.
- Captura en Mailpit, seguimiento firmado, métricas agregadas y PDF después del cierre.
- Por área y edad, grupos de menos de cinco personas sin conteos ni tasas; protección complementaria frente a reconstrucción por resta.

Los ensayos que adelantan el reloj o preparan antecedentes ficticios se identifican en sus reportes. No representan períodos de observación reales. Las cinco direcciones de la tanda externa pertenecen a una misma titular: su recepción e interacción verifican el circuito, no la eficacia estadística de la plataforma.
