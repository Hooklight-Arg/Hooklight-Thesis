"""Bounded raster logos. The stored thumbnail contains no source metadata."""
import base64
import binascii
from io import BytesIO
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_LOGO_BYTES = 2 * 1024 * 1024
MAX_LOGO_TEXT = 4 * ((MAX_LOGO_BYTES + 2) // 3) + 32


def normalize_logo(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        if not isinstance(value, str) or len(value) > MAX_LOGO_TEXT:
            raise ValueError()
        header, encoded = value.split(',', 1)
        formats = {'data:image/png;base64': 'PNG', 'data:image/jpeg;base64': 'JPEG',
                   'data:image/webp;base64': 'WEBP'}
        if header not in formats:
            raise ValueError()
        content = base64.b64decode(encoded, validate=True)
        if not content or len(content) > MAX_LOGO_BYTES:
            raise ValueError()
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as image:
                if (image.format != formats[header] or getattr(image, 'n_frames', 1) != 1
                        or image.width > 4096 or image.height > 4096
                        or image.width * image.height > 4_000_000):
                    raise ValueError()
                image.load()
                thumbnail = ImageOps.exif_transpose(image).convert('RGBA')
                thumbnail.thumbnail((128, 128), Image.Resampling.LANCZOS)
                # Copy pixels into a fresh image to discard EXIF, comments and profiles.
                clean = Image.new('RGBA', thumbnail.size)
                clean.paste(thumbnail)
                output = BytesIO()
                clean.save(output, format='PNG', optimize=True)
        result = 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')
        if len(result) > 96000:
            raise ValueError()
        return result
    except (ValueError, TypeError, binascii.Error, OSError, UnidentifiedImageError,
            Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise ValueError('El logo debe ser PNG, JPG o WebP, de hasta 2 MB y 4 millones de píxeles, sin animación.') from exc
