import pytest
from pydantic import ValidationError
from app.educational_templates import EducationalEmail,render_email,validate_safe_email,template_hash,TEMPLATES


def content(template='notification'):
    return dict(template_id=template,subject='Aviso tributario',greeting='Hola {{RECIPIENT_LABEL}},',preheader='Comunicación',
        blocks=[{'kind':'heading','text':'Aviso disponible'},{'kind':'notice','text':'Hay una comunicación para {{ORGANIZATION_NAME}}.'},
            {'kind':'paragraph','text':'Consultá el detalle del aviso.'},{'kind':'list','items':['Aviso','Consulta']}],
        cta_label='Consultar aviso',footer='Notificaciones',risk_signals=['Comunicación inesperada'])


@pytest.mark.parametrize('template',TEMPLATES)
def test_owned_template_recreates_order_and_safe_components(template):
    html=render_email(content(template),'Marca · Notificaciones')
    assert validate_safe_email(html,allow_bindings=True)
    assert html.index('Aviso disponible')<html.index('Hay una comunicación')<html.index('Consultá el detalle')
    assert html.count('{{TRACKING_LINK}}')==1 and len(template_hash(template))==64


def test_provider_markup_is_escaped_and_never_becomes_html():
    data=content();data['blocks'][1]['text']='<script>alert(1)</script>'
    html=render_email(data,'Marca')
    assert '<script>' not in html and '&lt;script&gt;' in html


@pytest.mark.parametrize('value',['XXXX','$$$$','[NOMBRE]','https://attacker.example/','data:text/html,a','javascript:alert(1)','Aviso\r\nBcc: a'])
def test_missing_data_and_generated_urls_rejected(value):
    data=content();data['subject']=value
    with pytest.raises(ValidationError):EducationalEmail.model_validate(data)


@pytest.mark.parametrize('payload',['<script>x</script>','<form></form>','<svg></svg>','<p onclick="x">X</p>',
    '<p style="background:url(https://attacker.example)">X</p>','<p style="behavior:evil">X</p>',
    '<meta http-equiv="refresh" content="0">','<img src="data:image/svg+xml,x">',
    '<a href="javascript:evil">X</a>','<img srcset="https://attacker.example">'])
def test_allowlist_blocks_active_content_even_with_required_tracking(payload):
    html=render_email(content(),'Marca').replace('</body>',payload+'</body>')
    with pytest.raises(ValueError):validate_safe_email(html,allow_bindings=True)
