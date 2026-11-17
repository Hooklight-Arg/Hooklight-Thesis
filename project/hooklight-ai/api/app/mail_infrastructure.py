"""Infrastructure hints are not reputation checks, authentication or allowlists."""
import re


TEMPORARY_ROOTS = {'trycloudflare.com', 'ngrok.io', 'ngrok.app', 'ngrok.dev', 'ngrok-free.app',
                   'ngrok-free.dev', 'loca.lt', 'serveo.net', 'localhost.run', 'lhr.life', 'pinggy.link', 'tunnelmole.net'}
TRACKING_ROOTS = {'sendgrid.net', 'sendgrid.com', 'marketo.com', 'marketo.net', 'mktoweb.com', 'mktoresp.com',
                  'list-manage.com', 'mailchi.mp', 'mailchimp.com', 'exacttarget.com', 'safelinks.protection.outlook.com',
                  's7.exacttarget.com', 'sfdc-mktg.com', 'salesforce.com', 'eloqua.com', 'en25.com', 'en01.com', 'e.rs6.net'}


def under(domain, roots):
    return bool(domain) and any(domain==root or domain.endswith('.'+root) for root in roots)


def temporary_host(domain):
    return under(domain,TEMPORARY_ROOTS)


def tracking_host(domain, official_roots):
    if temporary_host(domain):
        return False
    if under(domain,TRACKING_ROOTS):
        return True
    # Custom em/click/links/mkt hosts only inside an explicitly official root.
    for root in official_roots:
        if root and domain.endswith('.'+root):
            prefix=domain[:-len(root)-1].split('.')[0]
            if re.fullmatch(r'(?:em\d*|click\d*|links?\d*|mkt\w*|email\d*|tracking)',prefix):
                return True
    return False
