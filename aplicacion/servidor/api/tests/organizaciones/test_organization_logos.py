import base64
from io import BytesIO

from PIL import Image, PngImagePlugin
import pytest

from app.models import IntakeSubmissionRequest
from app.organization_logos import normalize_logo


def raster(format='PNG', size=(300, 180), **options):
    output = BytesIO()
    image = Image.new('RGBA' if format=='PNG' else 'RGB', size, '#ea650a')
    image.save(output, format=format, **options)
    mime = {'PNG':'png','JPEG':'jpeg','WEBP':'webp'}[format]
    return 'data:image/'+mime+';base64,'+base64.b64encode(output.getvalue()).decode()


@pytest.mark.parametrize('format',['PNG','JPEG','WEBP'])
def test_supported_rasters_become_small_deterministic_png(format):
    value = IntakeSubmissionRequest.validate_organization_logo(raster(format))
    assert value.startswith('data:image/png;base64,') and normalize_logo(value)==value
    with Image.open(BytesIO(base64.b64decode(value.split(',')[1]))) as image:
        assert image.size==(128,77) and image.mode=='RGBA' and not image.info


def test_optional_logo_stays_optional():
    assert normalize_logo(None) is None


def test_source_comments_are_removed():
    metadata=PngImagePlugin.PngInfo();metadata.add_text('Author','Private source comment')
    value=normalize_logo(raster(pnginfo=metadata))
    assert b'Private source comment' not in base64.b64decode(value.split(',')[1])


@pytest.mark.parametrize('value',[
    '', 'https://example.org/logo.png', 'data:image/svg+xml;base64,PHN2Zz4=',
    'data:image/png;base64,invalid!', 'data:image/png;base64,PGh0bWw+',
    'data:image/png;base64,', 'data:image/png;base64,'+'A'*2796208,
], ids=['empty','remote-url','svg','invalid-base64','fake-image','empty-image','oversize'])
def test_invalid_or_oversized_source_is_rejected(value):
    with pytest.raises(ValueError,match='logo'):normalize_logo(value)


def test_mismatched_mime_is_rejected():
    with pytest.raises(ValueError):normalize_logo(raster('JPEG').replace('image/jpeg','image/png'))


@pytest.mark.parametrize('size',[(4097,1),(2001,2000)])
def test_pixel_limits(size):
    with pytest.raises(ValueError):normalize_logo(raster(size=size))


def test_animation_is_rejected():
    output=BytesIO();first=Image.new('RGB',(12,12),'red');second=Image.new('RGB',(12,12),'blue')
    first.save(output,format='PNG',save_all=True,append_images=[second],duration=100,loop=0)
    with pytest.raises(ValueError):normalize_logo('data:image/png;base64,'+base64.b64encode(output.getvalue()).decode())
