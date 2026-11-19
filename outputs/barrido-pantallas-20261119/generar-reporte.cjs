const fs=require('node:fs'),path=require('node:path'),{spawnSync}=require('node:child_process');
const OUT=__dirname,ROOT=path.resolve(OUT,'../..');
const read=f=>fs.existsSync(OUT+'/'+f)?JSON.parse(fs.readFileSync(OUT+'/'+f,'utf8')):null;
const before=read('antes/resultados.json'),after=read('despues/resultados.json');
const extraBefore=[read('complemento-antes/resultados.json'),read('alcances-antes/resultados.json'),read('publico-antes.json'),read('filas-antes/resultados.json')].filter(Boolean);
const extraAfter=[read('complemento-despues/resultados.json'),read('alcances-despues/resultados.json'),read('publico-despues.json'),read('filas-despues/resultados.json')].filter(Boolean);
const sourceRows=x=>x?.results||x?.rows||[];
const requestIds=new Set((before.inventory.administrador['/v1/operator/requests?limit=100&include_resolved=true']?.body?.items||[]).map(r=>r.id));
function extraRoute(r){return r.route==='#/notifications'||(r.role==='administrador'&&/^#\/requests\//.test(r.route)&&!requestIds.has(r.route.split('/').at(-1)));}
function status(r){
 if(!r)return 'No repetida';
 if(r.fatal)return 'Arnés: '+r.fatal;
 if(r.error||r.harness_error)return 'Arnés: '+(r.error||r.harness_error).split('\n')[0];
 if(extraRoute(r)||r.route==='/intake/terms')return 'Arnés: ruta adicional no navegable';
 if(r.generic_error&&r.network?.some(n=>n.status===409))return 'FALLA: 409 secundario derriba el detalle';
 if(r.status>=400)return 'HTTP '+r.status;
 if(r.generic_error&&r.network?.every(n=>[403,404,422].includes(n.status)))return 'Acceso no disponible; mensaje genérico';
 if(r.generic_error)return 'FALLA: pantalla genérica';
 if(r.network?.length&&r.network.every(n=>n.status===409&&(n.url||n.path||'').includes('/live-tests/')))return 'Bloqueo esperado de vista previa; pantalla conservada';
 if(r.network?.length){if(r.network.every(n=>[403,404,422].includes(n.status)))return 'Rechazo esperado '+[...new Set(r.network.map(n=>n.status))].join('/');return 'Revisar red '+r.network.map(n=>n.status).join('/');}
 const consoleErrors=(r.console||[]).filter(s=>!s.includes("Failed to read the 'sessionStorage' property"));
 if(consoleErrors.length)return 'Revisar consola';
 if(r.csp?.length)return 'Revisar CSP';
 if(r.expected||/no disponible para esta cuenta/.test(r.title||''))return 'Rechazo esperado; mensaje específico';
 if((r.console||[]).some(s=>s.includes("Failed to read the 'sessionStorage' property")))return 'Vista cargada; error del arnés en iframe';
 if(r.ok===false)return 'Revisar contenido esperado';
 return 'OK';
}
function key(r){return [r.role,r.route,(r.label||'').replace(/http:\/\/127\.0\.0\.1:(8010|8026)/g,'api').replace(/http:\/\/127\.0\.0\.1:(8765|8776)/g,'web')].join('\t');}
const a=new Map([...before.results,...extraBefore.flatMap(sourceRows)].filter(r=>r.role&&r.route).map(r=>[key(r),r]));
const b=new Map([...after.results,...extraAfter.flatMap(sourceRows)].filter(r=>r.role&&r.route).map(r=>[key(r),r]));
const keys=[...new Set([...a.keys(),...b.keys()])].sort();
const escape=s=>String(s??'').replaceAll('|','&#124;').replaceAll('\n',' ');
const csv=s=>'"'+String(s??'').replaceAll('"','""')+'"';
const matrix=keys.map(k=>{const x=a.get(k),y=b.get(k),r=y||x;return {role:r.role,route:r.route,label:r.label||'',before:status(x),after:status(y),network_before:JSON.stringify(x?.network||[]),network_after:JSON.stringify(y?.network||[]),console_before:JSON.stringify(x?.console||[]),console_after:JSON.stringify(y?.console||[]),actual_after:y?.actual_route||'',evidence_before:x?.screenshot?'antes/'+x.screenshot:''};});
const columns=Object.keys(matrix[0]);
fs.writeFileSync(OUT+'/rutas-por-rol.csv','\uFEFF'+[columns.join(','),...matrix.map(r=>columns.map(c=>csv(r[c])).join(','))].join('\n')+'\n');
fs.writeFileSync(OUT+'/RUTAS.md','# Todas las rutas y subsecciones visitadas\n\nCada fila corresponde a un rol, ruta y subsección. Los intentos y los errores de arnés originales se conservan en los JSON. El CSV incluye la red y la consola sin filtrar. «No repetida» no significa aprobación.\n\n| Rol | Ruta | Subsección | Antes | Después |\n|---|---|---|---|---|\n'+matrix.map(r=>'| '+[r.role,'`'+r.route+'`',r.label,r.before,r.after].map(escape).join(' | ')+' |').join('\n')+'\n');
const roles=['administrador','gestor','aprobador','analista','partner-admin','partner-gestor','partner-analista'];
const latest=new Map(after.results.map(r=>[[r.role,r.route].join('\t'),r]));
const beforeFailures=before.results.filter(r=>r.generic_error&&r.network.some(n=>n.status===409&&(n.url||'').includes('/emails/')));
const historicalFailures=before.results.filter(r=>r.generic_error&&r.network.some(n=>n.status===409&&(n.url||'').includes('/live-tests/')));
const failedEmailIds=new Set(beforeFailures.flatMap(r=>r.network.map(n=>n.url.match(/\/emails\/([^/]+)/)?.[1]).filter(Boolean)));
const summary={date:'2026-11-19',core_before:before.results.length,core_after_attempts:after.results.length,core_after_unique:latest.size,rows:matrix.length,
 before_409_screen_failures:beforeFailures.length,before_affected_email_identities:failedEmailIds.size,before_historical_preview_failures:historicalFailures.length,
 after_generic_errors:[...latest.values()].filter(r=>r.generic_error&&!extraRoute(r)).length,
 after_harness_errors:[...latest.values()].filter(r=>r.harness_error).length,
 after_unexpected_http:[...latest.values()].flatMap(r=>r.network.filter(n=>n.status>=500||(![403,404,422].includes(n.status)&&!(n.status===409&&!r.generic_error&&(n.url||'').includes('/live-tests/'))))).length,
 catalog_brands_before:sourceRows(extraBefore[0]).filter(r=>r.label?.startsWith('data-bc-brand=')).length,
 catalog_brands_after:sourceRows(extraAfter[0]).filter(r=>r.label?.startsWith('data-bc-brand=')).length,
 catalog_references_before:sourceRows(extraBefore[0]).filter(r=>r.label?.startsWith('data-bc-review=')).length,
 catalog_references_after:sourceRows(extraAfter[0]).filter(r=>r.label?.startsWith('data-bc-review=')).length,
 pdfs_before:sourceRows(extraBefore[0]).filter(r=>r.label==='Informe PDF'&&r.ok).length,
 pdfs_after:sourceRows(extraAfter[0]).filter(r=>r.label==='Informe PDF'&&r.ok).length,
 roles:roles.map(role=>({role,before:before.results.filter(r=>r.role===role).length,after:[...latest.values()].filter(r=>r.role===role).length})),
 regression:read('regresion/resultados.json'),permissions:read('regresion/permisos.json'),historical_preview:read('regresion/prueba-historica.json'),installed:false,pushed:false,auxilio_updated:false};
for(const stage of ['antes','despues']){
 const cards=new Map(sourceRows(read('filas-'+stage+'/resultados.json')).filter(r=>r.route).map(r=>[key(r),r]));
 summary['cards_'+stage]=Object.fromEntries(['Usuario','Plan','Suscriptor','Registro analizado'].map(label=>[label,[...cards.values()].filter(r=>r.label?.startsWith(label)).length]));
 const pages=new Map(sourceRows(read('publico-'+stage+'.json')).map(r=>[r.route,r]));
 summary['public_'+stage]={routes:pages.size,observations:[...pages.values()].filter(r=>!r.ok).length,csp_violations:[...pages.values()].reduce((n,r)=>n+(r.csp?.length||0),0)};
}
fs.writeFileSync(OUT+'/resumen.json',JSON.stringify(summary,null,2));
const git=spawnSync('git',['log','-1','--format=%h %s'],{cwd:ROOT,encoding:'utf8'}).stdout.trim();
const report=`# Pedido 1 — Barrido de pantallas y favicon

Fecha: 19/11/2026. Documento rector: \\_traspaso-claude-20261112/prompts/prompt_MAESTRO_pedidos_19-11.md, Pedido 1; detalle: prompt_barrido_pantallas_codex.md.

## Resultado

Se corrigió la caída completa del detalle de correo ante un 409 de destinatarios. Las lecturas de paneles secundarios tienen aviso propio y reintento. Los rechazos de permisos muestran un mensaje específico. El favicon de Hooklight se sirve en la web y la API, con enlaces en los paneles y formularios.

**La instalación se reserva para el Pedido 7**, como dispone el maestro sobre el archivo detallado. No se reemplazaron servicios instalados, no se aplicaron migraciones ni seeds, no hubo push y no se actualizó el auxilio.

El recorrido inicial registró **${summary.core_before} visitas** con los siete roles. La matriz completa tiene **${matrix.length} filas** al sumar fichas, búsquedas, informes y alcances. La pasada posterior tiene ${summary.core_after_unique} rutas únicas y ${summary.core_after_attempts} intentos registrados. [Tabla completa por rol](RUTAS.md) · [CSV con red y consola](rutas-por-rol.csv) · [Resumen verificable](resumen.json).

| Rol | Visitas iniciales | Rutas posteriores únicas |
|---|---:|---:|
${summary.roles.map(r=>'| '+r.role+' | '+r.before+' | '+r.after+' |').join('\n')}

## Alcance real

El menú habitual muestra 15 organizaciones y 27 campañas. El inventario ampliado autorizado incluye 33 organizaciones, 42 campañas, **los 48 correos** y **las 54 revisiones**. La base física contiene 34 organizaciones y 44 campañas: la proyección autorizada excluye registros que no deben aparecer en el panel. No se forzó su acceso.

Se visitaron los 25 correos canónicos de las 25 campañas de demostración v2 y también los otros 23: no se aplicó muestreo. Se recorrieron resumen, contenido, destinatarios, programación, revisión y resultados; organizaciones, solicitudes y constancias; productos, administración, cuenta y los tres roles Partner. Las tres cuentas operativas no administradoras se comprobaron además en sus **tres organizaciones asignadas**, cambiando de contexto con el endpoint real antes de enumerar sus recursos.

El complemento abrió ${summary.catalog_brands_before}/${summary.catalog_brands_after} fichas de marcas y ${summary.catalog_references_before}/${summary.catalog_references_after} referencias, antes/después. Se validaron ${summary.pdfs_before}/${summary.pdfs_after} descargas PDF con encabezado binario válido, antes/después. Los tipos del buscador se consultaron por separado: hasta 10 resultados de cada tipo, o todos los existentes cuando eran menos; los totales y destinos están en los JSON de complemento. Algunos tipos conducen a un directorio común, según el contrato actual del buscador. No se aprobaron referencias ni se comprobaron fuentes externas.

Se abrieron también **62 fichas de operadores, 4 planes, 24 suscriptores y 411 registros analizados (196 Guard + 215 Verify)**, antes y después, con paginación completa. Las fichas de edición se cerraron sin guardar. Las 15 páginas públicas de la última pasada posterior no tuvieron observaciones de red, JavaScript o CSP.

## Fallas y correcciones

1. **409 secundario que sustituía el detalle entero.** Hubo ${summary.before_409_screen_failures} caídas de pantalla registradas, correspondientes a ${summary.before_affected_email_identities} identidades de correo; las entradas por correo, versión y alias se registran por separado. El diagnóstico inicial del prompt no explicaba todos los casos. En el correo señalado, la API respondió: «La solicitud y todos los sistemas deben estar aprobados antes de generar borradores». La regla de estado permitía algunas campañas programadas; el bloqueo se producía al resolver la lista autorizada para la vista previa. Se comparte la regla de estado del backend y la lectura devuelve capacidades calculadas con los requisitos reales. Si no se puede editar, se usa el conjunto de destinatarios guardado y se explica el bloqueo. Se conserva la revisión de referencias del aprobador cuando corresponde.
2. **Lecturas secundarias sin aislamiento.** Vista previa, versiones, decisiones, destinatarios, revisión de lote y solicitud dentro de la organización muestran su error en el apartado afectado, con reintento y protección frente a una navegación posterior. Una falla de revisión de lote no etiqueta los correos como validados ni habilita su aprobación. El aviso persiste al cambiar de pestaña. El componente de campaña es compartido con Partner; sus acciones secundarias ya tenían manejo local.
3. **Vista previa de prueba histórica.** Se encontró otro 409: «La prueba requiere exactamente un borrador generado y revisable». Ahora conserva la pantalla de campaña y muestra el bloqueo en su apartado; los controles de aprobación y envío quedan deshabilitados. [Antes](regresion/prueba-historica-antes.png) · [Después](regresion/prueba-historica-despues.png) · [Regresión](regresion/prueba-historica.json).
4. **Denegaciones con encabezado genérico.** Las rutas restringidas distinguen «Recurso no disponible para esta cuenta» de una falla de carga. No se modificaron permisos ni aislamiento.
5. **Favicon ausente.** Antes, /favicon.ico devolvía 404 tanto en 8010 como en 8765. Se derivó el ICO de 64 px del emblema vectorial existente del panel; se conserva la fuente SVG. La API ofrece el archivo con tipo image/x-icon y la web lo sirve como estático. Los HTML usan /favicon.ico y los scripts modificados cambian su versión de caché.

## Evidencia visual y regresiones

- [Correo caído antes](antes/administrador-454.png) → [correo completo después, oscuro](regresion/correo-1440-dark.png).
- [Después en claro](regresion/correo-1440-light.png), [390 px claro](regresion/correo-390-light.png), [390 px oscuro](regresion/correo-390-dark.png).
- [Fallo de destinatarios aislado](regresion/fallo-Destinatarios.png), [vista previa](regresion/fallo-Vista%20previa.png), [historial](regresion/fallo-Decisiones.png), [campaña](regresion/fallo-campana.png), [solicitud](regresion/fallo-solicitud.png), [permisos antes](antes/analista-10.png) y [después](regresion/permisos.png).
- Python: **153 PASS**, sin omisiones en la selección relacionada. [Log](pytest-cierre.log).
- Node: **17 PASS** de navegación. [Log](node-final.log).
- Navegador: [regresiones de lectura y reintento](regresion/resultados.json), [cuatro rechazos de permisos](regresion/permisos.json). Son fallos controlados en el clon, no incidentes de la instalación.

## Ensayo aislado y problemas del arnés

Se verificaron las 25 huellas v2 y se obtuvo un dump actual de hooklight_app, comprobado con pg_restore --list. [Respaldo y SHA-256](respaldo.json) · [Listado](respaldo-listado.txt) · [Huellas iniciales](huellas-antes.txt).

Docker creó recursos propios en hooklight-pruebas, pero quedó esperando al crear redes o iniciar contenedores, incluso sin red. Se cancelaron solo clientes CLI de esta tarea. Se continuó con PostgreSQL portable 15.20 en 127.0.0.1:25489, base hooklight_barrido y datos exclusivos, restaurando el dump. La aplicación de prueba usa 8026, el sitio 8776. Se restituyeron los roles y permisos del visor de datos en el clon; se ejecutó ANALYZE y se desactivó JIT solo en esa base de prueba. La identidad de las consultas históricas requirió la clave de privacidad existente: la revisión automática rechazó inicialmente su lectura. Martina la autorizó expresamente solo en memoria para esta prueba; se repitieron las vistas afectadas y no se guardó ni mostró la clave. El sitio del puerto de prueba usa un proxy GET hacia la API del clon y conserva la cabecera de visitante. Los trabajos de fondo de la aplicación se mantuvieron apagados; no se habilitaron envíos reales. No se construyó una imagen Docker candidata.

La verificación pública detectó una regresión de la primera candidata: un decorador de la ruta /intake/renewal-diff.js quedó unido al favicon. Se corrigió antes del commit y se agregaron dos regresiones que exigen el JavaScript original en sus dos rutas; la instalación no recibió esa candidata.

Se corrigieron y conservaron los intentos del arnés: nombre de tabla/campo del directorio; escrituras de sessionStorage limitadas al marco principal para no tocar iframes inertes; navegación repetida por fragmentos; apertura del historial antes de pulsar su reintento; selector inequívoco de pestañas; espera ampliada para la copia portable; configuración de salud y del visor del clon. El primer recorrido también recogió enlaces de secciones ocultas y convirtió algunos pendientes de otra clase en rutas de solicitudes: se registran como rutas adicionales del arnés, nunca como fallas del producto. La campana de notificaciones es un panel, no #/notifications. Los HTTP 403/404/422 esperados y sus mensajes de consola permanecen en la evidencia.

## Instalación, integridad y recursos al cierre

Pendiente de la instalación conjunta del Pedido 7. La versión instalada sigue siendo bcd433f. Se conserva el dump de esta tarea para reproducción; no se borraron respaldos ni imágenes. El auxilio permaneció apagado y sin cambios. El [cierre verificado](cierre.json) confirma API y web instaladas con HTTP 200, **25/25 huellas v2** en la instalación y en la copia, recibo v2 aplicado y las 25 campañas preservadas. Los puertos de prueba 8026, 8776 y 25489 quedaron cerrados; la clave autorizada dejó de estar en los procesos de prueba. [Runtime instalado](runtime-final.json) · [Huellas de la instalación](integridad-local-final.json) · [Huellas de la copia](huellas-copia-final.txt).

Quedan para revisión tres contenedores de base en estado Created de los intentos Compose de esta tarea, sus cuatro volúmenes de datos/socket (no utilizados por el ensayo efectivo) y el directorio de la base portable apagada. [Nombres exactos](docker-propios-final.txt). No se inició una limpieza ni se borraron recursos. No existe una imagen candidata nueva ni un respaldo de instalación de este pedido, porque no se instaló.

Estado Git al generar este informe: ${git}. El commit de corrección es **dfb1825**, con 30 archivos propios; su manifiesto y huellas de fuente están en [codigo-commit.json](codigo-commit.json). El commit paralelo del Pedido 2 no se atribuye a esta tarea; aquí solo se incluyen los cambios propios del Pedido 1.
`;
fs.writeFileSync(OUT+'/REPORTE.md',report);
console.log(JSON.stringify(summary,null,2));
