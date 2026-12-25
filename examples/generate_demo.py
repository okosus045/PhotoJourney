#!/usr/bin/env python3
"""Generate synthetic images only; no external assets."""
from pathlib import Path
from shutil import copyfile
from PIL import Image, ImageDraw


def generate(root):
    root = Path(root)
    root.mkdir(exist_ok=True, parents=True)
    im = Image.new('RGB', (960, 640), '#97b9d1')
    d = ImageDraw.Draw(im)
    d.ellipse((680, 65, 810, 195), fill='#e9cf75')
    d.polygon([(0, 390), (260, 100), (550, 405), (740, 210), (960, 440), (960,640), (0,640)], fill='#526d61')
    d.polygon([(0,470), (480,380), (960,475), (960,640), (0,640)], fill='#294b43')
    d.rectangle((120, 420, 230, 535), fill='#b87f4e')
    d.polygon([(95,420),(175,340),(250,420)], fill='#783e36')
    im.save(root/'landscape-original.png')
    copyfile(root/'landscape-original.png', root/'landscape-copy.png')
    im.resize((480,320), Image.Resampling.LANCZOS).save(root/'landscape-compressed.jpg', quality=80)
    im.crop((96,64,864,576)).save(root/'landscape-crop.png')
    other = Image.new('RGB',(960,640),'#212431')
    d = ImageDraw.Draw(other)
    for i in range(10):
        d.rectangle((i*96, 0, i*96+40, 640), fill='#d395ab')
    other.save(root/'unrelated.png')

if __name__ == '__main__':
    generate(Path(__file__).parent / 'demo_photos')
