# Pruebas realizadas

## Acceso en el servidor

Sitio: [Hooklight](https://hooklight.org). Operador: [Panel operativo](https://api.hooklight.org/operator/).

Estado al 2 de diciembre de 2026: **sitio y panel operativos con HTTPS y estructura 116**. Se verificaron el dominio principal, la redirección de www, readiness y panel. Martina confirmó el ingreso real con Google y la visualización de las 25 campañas de defensa. WF10/11/12/13 y los cuatro dashboards de Grafana están publicados. El ingreso del operador requiere que la cuenta tenga el rol y el alcance correspondientes. No se publican contraseñas de cuentas locales en Internet.

La ampliación posterior del diseño de correos a todo el catálogo se encuentra validada en una candidata de QA; su instalación en el servidor es un paso separado. Una captura de esa candidata no acredita instalación en producción.

## Evaluación local segura

El entorno de evaluación utiliza cuentas ficticias, API, sitio, PostgreSQL y Mailpit propios. Todos los contenedores nuevos pertenecen a `hooklight-pruebas`. Los mensajes capturados en Mailpit no salen a Internet.

Desde v1.4 alcanza con Docker Desktop: se descarga el ZIP del repositorio y se hace doble clic en `INSTALAR_HOOKLIGHT.cmd`. El asistente (`pruebas/asistente-instalacion.ps1`) corre con el Windows PowerShell que trae Windows, revisa Docker, elige puertos y red libres, llama a este mismo kit y termina con una autoprueba. Los pasos están en la [Guía](GUIA.md#opción-2--instalarlo-en-tu-computadora).

Desde una terminal, con Git, Docker Desktop con contenedores Linux y Windows PowerShell o PowerShell 7:

```powershell
git clone https://github.com/Hooklight-Arg/Hooklight-Thesis.git Hooklight-Thesis
cd Hooklight-Thesis
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1
```

Abrí [el sitio local](http://127.0.0.1:19471/), [el panel](http://127.0.0.1:19471/operator/) y [Mailpit](http://127.0.0.1:19472/). El instalador construye la candidata desde el código del clon, aplica las migraciones hasta 117 y genera secretos y claves nuevas. La 117 alinea la validación SQL con el horario configurado y permite marcas del catálogo en días ordinarios; conserva las restricciones de feriados y autorización. El servidor publicado continúa en 116 hasta instalar esa ampliación por separado. La guía privada de las 14 cuentas queda en `outputs/evaluador-local/estado/cuentas/`. No copiar `.env`, `secrets/`, `outputs/` ni datos de otra instalación. Esta instalación crea datos ficticios reproducibles; no incluye el historial privado de las 25 campañas de defensa.

```powershell
# Suite Python + interfaz Node; las pruebas específicas de PostgreSQL usan el Compose E2E.
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1 -Accion pruebas
# Backup verificado y restauración en otra base del mismo kit aislado (una vez).
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1 -Accion restauracion
# Detener o volver a encender exclusivamente los servicios de este kit, conservando sus datos.
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1 -Accion detener
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1 -Accion iniciar
# Quitar solo esta instalación: sus contenedores, volumen, red e imágenes, por nombre y sin forzar.
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1 -Accion desinstalar
```

La primera instalación y su restauración a 116 están verificadas. También se ensayó un clon Git limpio del commit `8fb1692`: arranque, migración 116, acceso al panel, 2.247 casos Python con PASS documentado mediante la suite general y familias PostgreSQL, 72 Node y restauración en una segunda base. Las ampliaciones posteriores se identifican en su propia evidencia. No se usa `compose down`, `prune` ni `--remove-orphans`. Si falla un paso, se conserva el kit para diagnóstico; no reinicies la instalación sobre la misma base a ciegas.

La repetición desde un clon limpio de `47cc90e` verificó la candidata ampliada: estructura 117, secretos y cuentas nuevos, Mailpit, login del panel en claro/oscuro y escritorio/celular, y restauración a 117 en otra base del kit. Los 2.400 casos Python tienen PASS documentado al combinar 2.292 aprobados de la suite general con los 108 que requieren las familias PostgreSQL; Node aprobó 72/72. Son ejecuciones complementarias identificadas, no una única ejecución de 2.400 casos sin omisiones.

La repetición completa de los E2E sobre 117 aprobó 142/142 casos, sin fallas ni omitidos, en catorce recorridos y dos barridos. Los PASS conviven con 79 hallazgos medios/bajos conservados en sus reportes. El ensayo de Guard en Outlook web utiliza fixtures de navegador; no acredita un buzón real de Microsoft.

## Qué observar

- Registro, verificación y recuperación; planes y límites de productos.
- Diferencias entre administrador, gestor, aprobador y analista; aislamiento de empresas y carteras Partner por API.
- Creación de una solicitud ficticia, revisión, preparación de campaña, generación, aprobación por otro puesto y agenda.
- Selección de marcas del catálogo según los sistemas declarados y autorizados de la empresa, área y cargo. La empresa destinataria puede ser ficticia y la marca simulada pertenecer al catálogo real; son datos distintos. El transporte técnico sigue siendo de Hooklight.
- Captura en Mailpit, seguimiento firmado, métricas agregadas y PDF después del cierre.
- Por área y edad, grupos de menos de cinco personas sin conteos ni tasas; protección complementaria frente a reconstrucción por resta.

Los ensayos que adelantan el reloj o preparan antecedentes ficticios se identifican en sus reportes. No representan períodos de observación reales. Las cinco direcciones de la tanda externa pertenecen a una misma titular: su recepción e interacción verifican el circuito, no la eficacia estadística de la plataforma.
