# Guía de Hooklight

Esta guía te acompaña paso a paso para conocer Hooklight. Hay dos formas de hacerlo:

<p align="center"><img src="../imagenes/diagramas/dos-formas.png" alt="Dos formas de conocer Hooklight: desde el navegador o en tu computadora" width="820"></p>

👉 **Si no sabés cuál elegir, usá la Opción 1.** No hay que instalar nada.

> 📸 Las capturas de esta guía son ejemplos con **datos ficticios**.

---

## Opción 1 · Desde el navegador

### Paso 1. Conocé el sitio (no hace falta cuenta)

1. Abrí **[hooklight.org](https://hooklight.org)**.
2. En el menú de arriba tocá **Soluciones** para ver los productos: **Simulator**, **Verify**, **Guard**, **Academy** y **Partner**.
3. Tocá **Planes** para ver las opciones **Gratis**, **Plus** y **Pro**.
4. Más abajo vas a encontrar la guía **«los primeros cinco pasos»**. Es lo que Hooklight le explica a una persona que hizo clic en un correo falso.

<p align="center"><img src="../imagenes/capturas/sitio-inicio.png" alt="Página de inicio de hooklight.org" width="820"></p>

### Paso 2. Entrá al panel

1. Abrí **[el panel de Hooklight](https://api.hooklight.org/operator/)**.
2. Elegí una de las **tres cuentas de demostración**. Escribí el **Correo** y la **Contraseña** que figuran en el anexo **«Acceso a la demostración»** del informe y tocá **Ingresar**:
   - **Gerente demo:** crea y prepara campañas dentro de la **Organización de demostración**.
   - **Aprobador demo:** revisa y aprueba las campañas de esa organización; **siempre debe aprobar otra persona**.
   - **Analista demo:** consulta resultados, incluidas las **25 campañas de defensa**, sin modificar nada.
3. Si tu cuenta ya tiene acceso autorizado con Google, también podés tocar **Continuar con Google**. Hooklight no ve ni guarda tu contraseña de Google. Si aparece un aviso de que la cuenta no tiene acceso, usá una de las cuentas demo.

<p align="center"><img src="../imagenes/capturas/panel-ingreso.png" alt="Pantalla para iniciar sesión en el panel" width="420"></p>

> 🔒 **Podés probar con tranquilidad.** **Gerente demo** crea campañas y **Aprobador demo** las aprueba —siempre otra persona—, únicamente dentro de la **Organización de demostración**. **Analista demo** consulta resultados, incluidas las **25 campañas de defensa** distribuidas entre ocho organizaciones, sin modificar nada. Ninguna de estas cuentas administra usuarios. Las credenciales están en el anexo del informe.

> 📬 ¿Querés recibir el correo simulado en tu propia casilla? Escribinos a hooklightar@gmail.com y te sumamos como destinatario de la organización de prueba. Solo se envía a quien lo pide.

### Paso 3. Recorré el panel

A la izquierda tenés el menú: **Inicio**, **Organizaciones**, **Campañas**, **Pendientes**, **Actividad** y **Métricas**.

**1. Organizaciones.** Son las empresas e instituciones que usan Hooklight. Tocá cualquiera para ver sus campañas.

<p align="center"><img src="../imagenes/capturas/panel-organizaciones.png" alt="Lista de organizaciones en el panel" width="820"></p>

**2. Una campaña por dentro.** Cada campaña tiene pestañas que siguen su recorrido: **Resumen**, **Contenido (correos)**, **Destinatarios**, **Programación**, **Revisión** y **Resultados e informe**. Arriba se ve en qué paso está.

<p align="center"><img src="../imagenes/capturas/campana-detalle.png" alt="Detalle de una campaña con su recorrido paso a paso" width="820"></p>

**3. Los resultados.** En **Resultados e informe** ves cuántos correos se enviaron y cuántas personas los abrieron o hicieron clic, siempre en números agrupados.

<p align="center"><img src="../imagenes/capturas/campana-resultados.png" alt="Resultados de una campaña: enviados, abiertos, clics y tasa de clic" width="820"></p>

**4. El informe.** Al cerrar la campaña, Hooklight genera un **informe en PDF** para la organización, con lo que pasó y qué conviene reforzar.

<p align="center"><img src="../imagenes/capturas/informe-pdf.png" alt="Páginas del informe en PDF de una campaña" width="720"></p>

**5. Si querés probar:** usá **Gerente demo** para crear una campaña en la organización de prueba y revisar el correo que propone la plataforma. Después, **otra persona**, con **Aprobador demo**, debe revisarlo y aprobarlo. Con **Analista demo** podés consultar los resultados.

> 👥 **Privacidad:** los resultados se muestran agrupados por área; el informe individual solo a pedido. Si un grupo tiene menos de cinco personas, no se muestran números, para que nadie pueda ser identificado.

### ¿Cómo empieza una campaña?

Nada se envía sin una autorización aceptada en el formulario. La organización completa estos 7 pasos:

<p align="center"><img src="../imagenes/diagramas/formulario.png" alt="Los 7 pasos del formulario de autorización" width="860"></p>

Y así sigue el recorrido completo:

<p align="center"><img src="../imagenes/diagramas/campana.png" alt="El recorrido de una campaña en seis pasos" width="820"></p>

### Los otros productos

**Verify:** pegás un mensaje o un enlace sospechoso y te explica las señales de alerta, sin pedirte contraseñas. Entrá desde **Soluciones → Verify** en el sitio.

<p align="center"><img src="../imagenes/capturas/verify.png" alt="Pantalla de Hooklight Verify" width="820"></p>

**Guard:** una extensión del navegador que analiza el correo que elegís y te dice qué tan riesgoso es, y por qué.

<p align="center"><img src="../imagenes/capturas/guard.png" alt="La extensión Guard marcando un correo de práctica como crítico" width="720"></p>

**Academy:** prácticas breves y privadas según los riesgos detectados.

<p align="center"><img src="../imagenes/capturas/academy.png" alt="Pantalla de Hooklight Academy" width="820"></p>

---

## Opción 2 · Instalarlo en tu computadora

Se instala una copia completa de Hooklight, separada de todo lo demás y con **datos ficticios**: el sitio, el panel operativo, el panel **Partner** y un buzón de prueba. Los correos **no salen a internet**: quedan en ese buzón, que podés abrir desde el navegador. Funciona en **Windows 10 u 11**.

### Antes de empezar

Solo necesitás **[Docker Desktop](https://www.docker.com/products/docker-desktop/)**. Si no lo tenés, el instalador te lleva a la página oficial y te espera mientras lo instalás. La primera instalación tarda entre 20 y 40 minutos y ocupa unos 8 GB de disco.

### Instalación con doble clic

1. Descargá Hooklight: en la [página del repositorio](https://github.com/Hooklight-Arg/Hooklight-Thesis) tocá el botón verde **Code** y después **Download ZIP**.
2. Descomprimí el ZIP: clic derecho → **Extraer todo**.
3. Abrí la carpeta y hacé **doble clic en `INSTALAR_HOOKLIGHT`**.
   - Si Windows muestra un aviso de seguridad («Windows protegió su PC»), tocá **Más información** y después **Ejecutar de todas formas** (o **Ejecutar**). Aparece porque el archivo viene de internet.
4. El asistente te guía en cuatro pasos: revisa Docker Desktop, revisa la computadora, elige solo los puertos libres e instala. **Con Enter en cada pregunta se usa la opción recomendada.**
5. Antes de terminar se comprueba solo: servicios, base de datos, sitio, paneles, buzón, modo seguro de envío e ingreso con dos usuarios de prueba. Si todo da **[OK]**, abre el navegador con el panel y la lista de usuarios de prueba.

Al final te ofrece crear un acceso directo **Hooklight** en el escritorio.

### Después de instalarlo

Volvé a hacer doble clic en `INSTALAR_HOOKLIGHT` (o en el acceso directo **Hooklight**). Como ya está instalado, muestra un menú:

| Opción | Qué hace |
|---|---|
| **Abrir Hooklight** | Lo enciende si estaba apagado y abre el panel |
| **Ver los usuarios de prueba** | Abre la lista con usuario y contraseña de cada perfil |
| **Abrir el buzón de prueba** | Muestra los correos simulados (Mailpit) |
| **Comprobar que todo funcione** | Repite la autoprueba |
| **Apagar Hooklight** | Lo apaga; los datos se conservan para la próxima vez |
| **Quitar Hooklight** | Borra esta copia (pide escribir BORRAR para confirmar); no toca nada más de tu computadora |

Las direcciones habituales son estas (si un puerto estaba ocupado, el asistente usa el siguiente libre y te lo muestra):

- **Sitio:** <http://127.0.0.1:19471/>
- **Panel operativo:** <http://127.0.0.1:19471/operator/>
- **Panel Partner:** <http://127.0.0.1:19471/partner/>
- **Buzón de prueba (Mailpit):** <http://127.0.0.1:19472/>

<p align="center"><img src="../imagenes/capturas/mailpit.png" alt="Buzón de prueba Mailpit con un correo simulado" width="720"></p>

### Usuarios de prueba

El instalador crea **14 cuentas ficticias** con contraseñas nuevas en cada instalación. Están en **Ver los usuarios de prueba** del menú (el archivo `USUARIOS-DE-PRUEBA.html` dentro de `outputs/evaluador-local/estado/cuentas/`), con el enlace para entrar y qué conviene probar con cada una.

| Grupo | Perfiles | Dónde se entra |
|---|---|---|
| **Hooklight** | Administrador, Gerente de campañas, Aprobador y Analista | Panel operativo |
| **Partner** | Admin, Gestor y Analista de **Partner Demo** | Panel Partner |
| **Clientes** | Una persona de cada empresa de demostración | Academy |
| **Productos** | Verify Gratis, Guard Gratis, Academy Gratis y Evaluador (sin límites) | Verify, Guard y Academy |

### Probá el circuito completo

1. Entrá al panel operativo como **Gerente de campañas** y creá una campaña.
2. **Otra persona** entra como **Aprobador** para revisarla y aprobarla.
3. Abrí el **buzón de prueba** y mirá el correo simulado.
4. Entrá como **Analista** y revisá los resultados.

### Probá el panel Partner

**Partner** es el panel de las consultoras que revenden Hooklight y acompañan a varias empresas a la vez. Cada Partner ve solo su **cartera**: sus empresas, sus campañas y su equipo.

<p align="center"><img src="../imagenes/capturas/panel-partner.png" alt="Inicio del panel Partner con las empresas de su cartera" width="820"></p>

1. Abrí el **panel Partner** y entrá como **Admin de Partner Demo**. En **Inicio** ves cuántas empresas tiene la cartera, las campañas activas y lo que espera tu revisión.
2. En **Empresas** están las dos empresas de la cartera. Tocá una para ver sus campañas.
3. En **Equipo** el Admin suma o quita personas de la consultora. Es el único perfil Partner que aprueba correos y, cuando está habilitado, lanza campañas.
4. Entrá como **Gestor de Partner Demo**: prepara campañas de las empresas de la cartera, pero la aprobación queda en manos del Admin.
5. Entrá como **Analista de Partner Demo**: consulta resultados e informes, sin modificar nada.

> 🔒 Un Partner nunca ve las empresas de otro Partner ni administra Hooklight.

### Para desarrolladores

El asistente usa el kit `pruebas/instalar-evaluador.ps1`, que también se puede correr desde una terminal, con Windows PowerShell o con PowerShell 7:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1                       # instalar
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1 -Accion iniciar        # encender
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1 -Accion detener        # apagar
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1 -Accion desinstalar    # quitar
```

Todo queda en `docker compose -p hooklight-pruebas`, con contenedores `hooklight-prueba-evaluador-local-*`, base, volumen y red propios.

---

## ¿Algo no funciona?

Escribinos a **[hooklightar@gmail.com](mailto:hooklightar@gmail.com)**.

## Para profundizar

- [Arquitectura](arquitectura.md): las piezas de la plataforma
- [Notas de la entrega](entrega-20261202.md)
- [Pruebas realizadas](PRUEBAS_REALIZADAS.md)
