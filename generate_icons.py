import os
from PIL import Image, ImageDraw

os.makedirs('src/assets', exist_ok=True)
icons = ['backup.png', 'connection.png', 'automation.png', 'activity.png', 'import.png', 'export.png', 'delete.png', 'eye.png', 'eye_off.png', 'folder.png', 'test.png', 'info.png', 'force.png', 'source.png', 'dest.png']

for i in icons:
    img = Image.new('RGBA', (64, 64), (59, 130, 246, 128))
    draw = ImageDraw.Draw(img)
    draw.text((10, 20), i[:3].upper(), fill='white')
    img.save(f'src/assets/{i}')
