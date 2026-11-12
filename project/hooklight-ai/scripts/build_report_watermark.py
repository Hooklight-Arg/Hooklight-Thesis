"""Build the report's white icon from the original web logo's alpha, offline."""
from pathlib import Path

from PIL import Image


def main():
    project = Path(__file__).resolve().parents[2]
    source = project / 'web' / 'hooklogo.png'
    target = project / 'hooklight-ai' / 'api' / 'app' / 'report_templates' / 'assets' / 'hook-icon-watermark.png'
    # Original 1536 x 1024 artwork: isolate the upper icon, excluding all lettering.
    with Image.open(source) as original:
        if original.mode != 'RGBA' or original.size != (1536, 1024):
            raise ValueError('Revisar el recorte: cambió el logo original.')
        alpha = original.crop((500, 165, 1060, 605)).getchannel('A')
        icon = Image.new('RGBA', alpha.size, 'white')
        icon.putalpha(alpha)
        icon.crop(alpha.getbbox()).save(target, optimize=True)
    print(target)


if __name__ == '__main__':
    main()
