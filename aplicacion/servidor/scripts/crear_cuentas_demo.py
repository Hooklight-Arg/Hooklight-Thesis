"""Provision the local demonstration and write its private credential guide."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5
import webbrowser

import psycopg
from psycopg.rows import dict_row

from app.passwords import hash_password, verify_password
from app.platform_administration import PARTNER_ROLES, ROLES


@dataclass(frozen=True)
class Account:
    group: str
    key: str
    role: str
    label: str
    panel: str
    objective: str
    can: str
    cannot: str
    expected: str
    organization: str | None = None

    @property
    def email(self):
        return f'hooklight.demo.{self.key}@example.com'


GROUPS = {'hooklight': 'Hooklight', 'partner': 'Partner', 'clientes': 'Clientes', 'productos': 'Productos'}
ORGANIZATIONS = {'partner': 'Partner Demo', 'directa': 'Demo Empresa Directa',
                 'resultados': 'Demo Comercio Sur', 'preparacion': 'Demo Taller Norte'}
ACCOUNTS = (
    Account('hooklight', 'administrador', 'platform_admin', 'Administrador de Hooklight', 'Operativo',
            'Ver toda la plataforma', 'Gestionar usuarios, planes y clientes, y consultar Auditoría',
            'Omitir las aprobaciones y los controles de las campañas', 'Abrí Administración → Usuarios y verificá que aparecen todos los puestos.'),
    Account('hooklight', 'aprobador', 'approver', 'Aprobador', 'Operativo',
            'Revisar y aprobar un formulario', 'Revisar solicitudes y aprobar campañas y referencias',
            'Gestionar usuarios de plataforma o preparar campañas como gestor', 'Entrá a Solicitudes. Los controles de revisión están disponibles cuando hay una solicitud pendiente.'),
    Account('hooklight', 'gestor', 'campaign_manager', 'Gerente de campañas', 'Operativo',
            'Preparar una campaña', 'Gestionar clientes y preparar campañas de su alcance',
            'Aprobar campañas o administrar la plataforma', 'Abrí Demo Taller Norte. La campaña está en preparación y la aprobación requiere otro puesto.'),
    Account('hooklight', 'analista', 'analyst', 'Analista', 'Operativo',
            'Ver resultados sin hacer cambios', 'Consultar campañas, resultados e informes de su alcance',
            'Modificar campañas o administrar usuarios', 'Abrí los resultados de Demo Comercio Sur. Podés consultarlos sin opciones de edición.'),
    Account('partner', 'partner-admin', 'partner_admin', 'Admin de Partner Demo', 'Partner',
            'Ver el circuito de aprobación y lanzamiento del partner', 'Administrar su equipo y clientes, y aprobar correos y lanzar cuando esté habilitado',
            'Administrar Hooklight ni acceder a otras carteras', 'Abrí Equipo y las dos empresas de Partner Demo. La campaña en preparación todavía requiere aprobación.',
            'partner'),
    Account('partner', 'partner-gestor', 'partner_manager', 'Gestor de Partner Demo', 'Partner',
            'Preparar una campaña como partner', 'Gestionar clientes y preparar campañas de su cartera',
            'Administrar el equipo, aprobar correos o lanzar campañas', 'Entrá a Demo Taller Norte y revisá la preparación. La aprobación queda reservada al administrador de la cartera.',
            'partner'),
    Account('partner', 'partner-analista', 'partner_analyst', 'Analista de Partner Demo', 'Partner',
            'Ver resultados de la cartera', 'Consultar sus clientes, campañas e informes',
            'Modificar clientes, correos o campañas', 'Abrí Demo Comercio Sur y consultá el informe de la campaña terminada.',
            'partner'),
    *(Account('clientes', f'cliente-{key}', 'member', name, 'Academy',
              f'Entrar como integrante de {name}', 'Usar los productos habilitados por su empresa',
              'Ingresar a Operativo o a Partner ni administrar campañas',
              'Iniciá sesión en Academy. Debe aparecer únicamente tu organización y su recorrido de aprendizaje.', key)
      for key, name in ORGANIZATIONS.items() if key != 'partner'),
    Account('productos', 'verify', 'member', 'Verify Gratis', 'Verify',
            'Llegar al límite del plan Gratis', 'Hacer tres consultas por semana en Verify',
            'Hacer otra consulta cuando se agota el cupo', 'Hacé tres consultas con texto ficticio. Después aparece «Sin consultas» y se deshabilita el botón.'),
    Account('productos', 'guard', 'member', 'Guard Gratis', 'Guard',
            'Comprobar el acceso de Guard', 'Consultar el estado de Guard y entrar a la extensión de Gmail',
            'Acceder a Academy con esta cuenta', 'Iniciá sesión. Guard debe figurar habilitado para la cuenta.'),
    Account('productos', 'academy', 'member', 'Academy Gratis', 'Academy',
            'Completar una lección de Academy', 'Abrir el recorrido de aprendizaje y guardar el progreso',
            'Usar Guard con esta cuenta', 'Abrí la primera lección y probá el ejercicio. Academy registra el progreso.'),
    Account('productos', 'evaluador', 'member', 'Evaluador', 'Verify',
            'Usar Verify, Guard y Academy sin límites de plan', 'Usar los tres productos con la misma identidad',
            'Administrar usuarios o campañas', 'Hacé dos consultas consecutivas en Verify. El chip debe seguir mostrando «Ilimitado».'),
)
START = (
    'Entrá primero a Operativo como Administrador para recorrer clientes, campañas, planes y Auditoría.',
    'Volvé a entrar como Aprobador, Gerente o Analista para recorrer las acciones de cada puesto.',
    'Entrá a Partner para ver su cartera de dos empresas, sus campañas y su equipo.',
    'Probá las cuentas de Clientes en Academy para ver la experiencia de cada empresa.',
    'Terminá con Verify, Guard y Academy. Guard también usa una extensión para Gmail.',
)
WORDS = ('Ala Alba Arena Aro Balsa Brisa Brote Canto Cedro Cielo Cipres Claro '
         'Cobre Costa Delta Duna Faro Flor Gema Gota Grano Haya Hoja Isla Lago '
         'Lino Lirio Llano Loma Luna Mapa Mar Menta Miel Mina Monte Nube Oasis '
         'Olmo Onda Orilla Palma Pino Plata Prado Rayo Remo Rio Roca Rosa Ruta '
         'Senda Sol Sur Tilo Trama Trigo Valle Vela Verde Viento Yema Zonda').split()


def demo_id(key):
    return uuid5(NAMESPACE_URL, f'https://example.com/hooklight/demo/v1/{key}')


def new_password(used):
    while True:
        value = '-'.join(secrets.choice(WORDS) for _ in range(4)) + f'-{secrets.randbelow(1000):03}'
        if value not in used:
            return value


def write_private(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.hooklight-demo-', delete=False) as stream:
        staged = Path(stream.name)
        try:
            os.chmod(staged, 0o600)
            stream.write(content.encode('utf-8'))
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def stored_passwords(path):
    if not path.is_file():
        return {}
    try:
        values = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(values, dict) or any(not isinstance(v, str) for v in values.values()):
            raise ValueError
        return values
    except (ValueError, OSError):
        raise SystemExit('El estado privado de credenciales no se pudo leer.') from None


def seed_organizations(db):
    for key, name in ORGANIZATIONS.items():
        oid = demo_id(f'org:{key}')
        domain = f'hooklight-demo-{key}.example.com'
        db.execute('''INSERT INTO organizations(id,name,industry,country,corporate_domain,organization_domains)
                      VALUES(%s,%s,'Demostración','Argentina',%s,jsonb_build_array(%s::text))
                      ON CONFLICT(id) DO NOTHING''', (oid, name, domain, domain))
        db.execute('''INSERT INTO organization_classifications(organization_id,classification,source,reason)
                      VALUES(%s,'demo','admin_review','Datos de demostración de la tesis')
                      ON CONFLICT(organization_id) DO NOTHING''',(oid,))
        sid = demo_id(f'subscriber:{key}')
        db.execute('''INSERT INTO entitlement_subscribers(id,kind,organization_id,plan_code)
                      VALUES(%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING''',
                   (sid, 'partner' if key=='partner' else 'company', oid, 'clients' if key=='partner' else 'pro'))
        db.execute('''INSERT INTO organization_entitlements(organization_id,subscription_id,email_analysis_enabled)
                      VALUES(%s,%s,hooklight_subscription_guard(%s)) ON CONFLICT(organization_id) DO NOTHING''',
                   (oid, sid, sid))
        if key in {'resultados', 'preparacion'}:
            client = demo_id(f'client:{key}')
            portfolio = demo_id('org:partner')
            db.execute('''INSERT INTO partner_clients(id,partner_organization_id,legal_name,trade_name,industry,
                          size_band,contact_name,contact_email,onboarding_status,operational_organization_id,notes)
                          VALUES(%s,%s,%s,%s,'Demostración','small','Contacto Demo',%s,'active',%s,
                                 'Cliente ficticio para evaluación de la tesis') ON CONFLICT(id) DO NOTHING''',
                       (client, portfolio, name, name, f'hooklight.demo.contacto-{key}@example.com', oid))
            db.execute('''INSERT INTO partner_client_products(id,partner_organization_id,client_id,product_code,status)
                          VALUES(%s,%s,%s,'simulator','active') ON CONFLICT(id) DO NOTHING''',
                       (demo_id(f'product:{key}:simulator'), portfolio, client))
        if key != 'partner':
            for number in range(1, 4):
                db.execute('''INSERT INTO participants(id,organization_id,name,first_name,last_name,email,consent)
                              VALUES(%s,%s,%s,'Persona','Demo',%s,false) ON CONFLICT(id) DO NOTHING''',
                           (demo_id(f'participant:{key}:{number}'), oid, f'Persona Demo {number}',
                            f'hooklight.demo.destinatario-{number}-{key}@example.com'))


def seed_campaigns(db):
    # Reuse the demo seed's participants/campaign/events model with reserved IDs.
    # Historical statistics are inserted directly. No delivery is planned.
    now = datetime.now(timezone.utc)
    for key, name, finished in (
        ('resultados', 'Demo · Medición finalizada', True),
        ('preparacion', 'Demo · Campaña en preparación', False),
    ):
        cid = f'tesis-demo-{key}'
        start = now - timedelta(days=9) if finished else None
        end = now - timedelta(days=8) if finished else None
        closed = now - timedelta(days=5) if finished else None
        inserted = db.execute('''INSERT INTO campaigns(id,organization_id,name,description,is_active,status,
                    execution_mode,start_date,end_date,started_at,completed_at,results_closed_at,tracking_status)
                    VALUES(%s,%s,%s,'Datos de demostración. Sin envíos de correo.',false,%s,
                           'local_safe',%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING RETURNING id''',
                   (cid, demo_id(f'org:{key}'), name, 'completed' if finished else 'draft', start, end,
                    start, end, closed, 'closed' if finished else 'pending')).fetchone()
        if inserted and finished:
            for number, events in enumerate((('sent','open','click'), ('sent','open'), ('sent',)), 1):
                for minute, kind in enumerate(events):
                    db.execute('''INSERT INTO events(user_id,campaign_id,event_type,event_time,user_agent)
                                  VALUES(%s,%s,%s,%s,'Hooklight · demostración sintética')''',
                               (demo_id(f'participant:{key}:{number}'), cid, kind,
                                (start + timedelta(minutes=minute)).replace(tzinfo=None)))


def account_row(db, account):
    uid = demo_id(f'user:{account.key}')
    rows = db.execute('''SELECT id,oidc_issuer,oidc_subject,email,local_password_hash FROM app_users
                         WHERE id=%s OR lower(email)=%s FOR UPDATE''', (uid, account.email)).fetchall()
    if rows and (len(rows)!=1 or rows[0]['id']!=uid or rows[0]['oidc_issuer']!='hooklight-local'
                 or rows[0]['oidc_subject']!=account.email or rows[0]['email']!=account.email):
        raise SystemExit(f'La identidad reservada {account.email} ya pertenece a otra cuenta.')
    return rows[0] if rows else None


def seed_account(db, account, previous, password):
    uid = demo_id(f'user:{account.key}')
    role = account.role if account.group=='hooklight' else None
    restricted = role is not None and role!='platform_admin'
    if previous is None:
        db.execute('''INSERT INTO app_users(id,oidc_issuer,oidc_subject,email,display_name,local_password_hash,
                      local_password_changed_at,platform_role,operator_scope_restricted)
                      VALUES(%s,'hooklight-local',%s,%s,%s,%s,now(),%s,%s)''',
                   (uid, account.email, account.email, account.label, hash_password(password), role, restricted))
    else:
        db.execute('''UPDATE app_users SET display_name=%s,is_active=true,platform_role=%s,platform_operator_active=true,
                      operator_scope_restricted=%s WHERE id=%s''', (account.label, role, restricted, uid))
        if not verify_password(password, previous['local_password_hash'] or ''):
            db.execute('UPDATE app_users SET local_password_hash=%s,local_password_changed_at=now() WHERE id=%s',
                       (hash_password(password), uid))
    if restricted:
        for key in ('directa','resultados','preparacion'):
            db.execute('INSERT INTO operator_scopes(user_id,organization_id) VALUES(%s,%s) ON CONFLICT DO NOTHING',
                       (uid,demo_id(f'org:{key}')))
    if account.organization:
        oid = demo_id(f'org:{account.organization}')
        db.execute('''INSERT INTO organization_memberships(id,user_id,organization_id,role)
                      VALUES(%s,%s,%s,%s) ON CONFLICT(user_id,organization_id) DO UPDATE
                      SET role=excluded.role,is_active=true''',
                   (demo_id(f'member:{account.key}'), uid, oid, account.role))
        if account.group=='partner':
            db.execute('''INSERT INTO partner_team_members(id,partner_organization_id,app_user_id,email,display_name,role,status)
                          VALUES(%s,%s,%s,%s,%s,%s,'active') ON CONFLICT(id) DO UPDATE
                          SET display_name=excluded.display_name,role=excluded.role,status='active' ''',
                       (demo_id(f'team:{account.key}'), oid, uid, account.email, account.label, account.role))
    if account.group=='productos':
        db.execute('''INSERT INTO entitlement_subscribers(id,kind,user_id,plan_code,evaluation,demo_product)
                      VALUES(%s,'person',%s,'free',%s,%s) ON CONFLICT(id) DO UPDATE
                      SET active=true,plan_code='free',evaluation=excluded.evaluation,demo_product=excluded.demo_product,
                          revision=entitlement_subscribers.revision+1,updated_at=now()
                      WHERE (entitlement_subscribers.active,entitlement_subscribers.plan_code,
                             entitlement_subscribers.evaluation,entitlement_subscribers.demo_product)
                         IS DISTINCT FROM (true,'free'::text,excluded.evaluation,excluded.demo_product)''',
                   (demo_id(f'subscriber:{account.key}'), uid, account.key=='evaluador',
                    account.key if account.key in {'guard','academy'} else None))


def provision(dsn, destination, regenerate, api, web):
    current = destination / '.hooklight-demo-estado.json'
    pending = destination / '.hooklight-demo-pendiente.json'
    # Hold a session lock through both the commit and publication on disk.
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as db:
        db.execute("SELECT pg_advisory_lock(hashtextextended('hooklight-demo-accounts-v1',0))")
        with db.transaction():
            saved = stored_passwords(current)
            interrupted = stored_passwords(pending)
            previous = {a.key: account_row(db, a) for a in ACCOUNTS}
            resolved = {}
            for account in ACCOUNTS:
                row = previous[account.key]
                if row:
                    candidates = (saved.get(account.key), interrupted.get(account.key))
                    value = next((p for p in candidates if p and verify_password(p,row['local_password_hash'] or '')), None)
                    if value:
                        resolved[account.key] = value
                    elif not regenerate:
                        raise SystemExit(f'Falta la contraseña vigente de {account.email}. Restaurá el archivo de estado o usá --regenerar.')
            if interrupted:
                write_private(current, json.dumps(resolved))
            passwords = {} if regenerate else resolved.copy()
            used = set(saved.values()) | set(interrupted.values())
            for account in ACCOUNTS:
                if account.key not in passwords:
                    value = new_password(used)
                    passwords[account.key] = value
                    used.add(value)
            write_private(pending, json.dumps(passwords))
            seed_organizations(db)
            seed_campaigns(db)
            for account in ACCOUNTS:
                seed_account(db, account, previous[account.key], passwords[account.key])
        pending.replace(current)
        write_guides(destination, passwords, api, web)


def panel_links(account, api, web):
    urls = dict(Operativo=api+'/operator/', Partner=api+'/partner/',
                Verify=web+'/soluciones/verify.html', Guard=web+'/soluciones/guard.html',
                Academy=web+'/soluciones/academy.html')
    names = ('Verify','Guard','Academy') if account.key=='evaluador' else (account.panel,)
    return [(name, urls[name]) for name in names]


def write_guides(destination, passwords, api, web):
    def account_markup(account):
        links = '<br>'.join(f'<a href="{escape(url)}" target="_blank" rel="noopener">Abrir panel {name} ↗</a>'
                            f'<small>{escape(url)}</small>' for name, url in panel_links(account,api,web))
        def copy(value):
            return f'<div class="copy"><code>{escape(value)}</code><button type="button" data-copy>Copiar</button></div>'
        return (f'<tr><td>{links}</td><th scope="row">{escape(account.label)}<small>{escape(account.role)}</small></th>'
                f'<td>{copy(account.email)}</td><td>{copy(passwords[account.key])}</td>'
                f'<td>{escape(account.can)}</td><td>{escape(account.cannot)}</td></tr>')

    nav = ''.join(f'<a href="#{key}">{name}</a>' for key, name in GROUPS.items())
    tables = ''.join(f'<section class="card" id="{key}"><h2>{name}</h2><div class="table-wrap" tabindex="0" role="region" aria-label="{name}"><table>'
                     '<thead><tr><th>Panel</th><th>Rol</th><th>Usuario</th><th>Contraseña</th><th>Puede</th><th>No puede</th></tr></thead><tbody>'
                     + ''.join(account_markup(a) for a in ACCOUNTS if a.group==key) + '</tbody></table></div></section>'
                     for key, name in GROUPS.items())
    with (Path(__file__).with_name('cuentas-demo.html')).open(encoding='utf-8') as stream:
        template = stream.read()
    fragments = {
        'NAV': nav,
        'GUIDE': '<a href="GUIA-HOOKLIGHT.html">← Volver a la guía</a>' if (destination/'GUIA-HOOKLIGHT.html').is_file() else '',
        'START': ''.join(f'<li>{escape(item)}</li>' for item in START),
        'OBJECTIVES': ''.join(f'<div><dt>{escape(a.objective)}</dt><dd><a href="#{a.group}">{escape(a.label)}</a></dd></div>' for a in ACCOUNTS),
        'ACCOUNTS': tables,
        'CHECKS': ''.join(f'<li><strong>{escape(a.label)}</strong> · {escape(a.expected)}</li>' for a in ACCOUNTS),
    }
    for name, value in fragments.items():
        template = template.replace(f'@@{name}@@', value)
    write_private(destination/'USUARIOS-DE-PRUEBA.html', template)

    lines = ['HOOKLIGHT · USUARIOS DE PRUEBA', 'Cuentas de uso local para la demostración de la tesis.',
             '', 'POR DÓNDE EMPEZAR', *START, '', 'QUIERO PROBAR']
    lines.extend(f'{a.objective} → {a.label}' for a in ACCOUNTS)
    for key, name in GROUPS.items():
        lines.extend(('', name.upper()))
        for a in (account for account in ACCOUNTS if account.group==key):
            urls = ' · '.join(f'{panel} {url}' for panel, url in panel_links(a, api, web))
            lines.extend((f'{a.label} ({a.role}) · {urls}', f'Usuario: {a.email}', f'Contraseña: {passwords[a.key]}',
                          f'Puede: {a.can}', f'No puede: {a.cannot}', ''))
    lines.extend(['QUÉ PROBAR Y QUÉ ESPERAR', *(f'{a.label} · {a.expected}' for a in ACCOUNTS)])
    write_private(destination/'USUARIOS-DE-PRUEBA.txt', '\n'.join(lines)+'\n')


def local_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme not in {'http','https'} or parsed.hostname not in {'127.0.0.1','localhost','::1'}
            or parsed.username or parsed.password or parsed.path not in {'','/'} or parsed.query or parsed.fragment):
        raise argparse.ArgumentTypeError('Indicá una dirección local sin ruta ni credenciales.')
    return value.rstrip('/')


def open_for_installer(html):
    if os.name == 'nt':
        script = ("$shell=New-Object -ComObject WScript.Shell\n"
                  "$shortcut=$shell.CreateShortcut(($shell.SpecialFolders.Item('Desktop') + '\\Usuarios de prueba.url'))\n"
                  "$shortcut.TargetPath=$env:HOOKLIGHT_DEMO_GUIDE_URI\n$shortcut.Save()")
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                       env={**os.environ,'HOOKLIGHT_DEMO_GUIDE_URI':html.as_uri()}, check=True)
    webbrowser.open(html.as_uri())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--salida', type=Path, required=True, help='Carpeta privada de instalación o de datos locales.')
    parser.add_argument('--api', type=local_url, default='http://127.0.0.1:8010')
    parser.add_argument('--web', type=local_url, default='http://127.0.0.1:8765')
    parser.add_argument('--regenerar', action='store_true')
    parser.add_argument('--instalador', action='store_true', help='Abrir el HTML y crear el acceso directo en Windows.')
    args = parser.parse_args()
    dsn = os.getenv('HOOKLIGHT_DATABASE_URL')
    if not dsn or os.getenv('HOOKLIGHT_ENVIRONMENT','local').strip().lower()!='local':
        parser.error('Se necesita la conexión de una instalación local de Hooklight.')
    if {a.role for a in ACCOUNTS if a.group=='hooklight'}!=set(ROLES) or {
            a.role for a in ACCOUNTS if a.group=='partner'}!=set(PARTNER_ROLES):
        parser.error('Hay nuevos puestos en el código. Actualizá las cuentas y la guía demo.')
    destination = args.salida.resolve()
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    provision(dsn, destination, args.regenerar, args.api, args.web)
    if args.instalador:
        open_for_installer(destination/'USUARIOS-DE-PRUEBA.html')
    counts = Counter(a.group for a in ACCOUNTS)
    print(f'Guías creadas para {len(ACCOUNTS)} cuentas en {destination} ({dict(counts)}).')


if __name__=='__main__':
    main()
