import os
from PIL import Image, ImageDraw

assets_dir = r"c:\Users\conta\Documents\Poneglyph-Backup\src\assets"
os.makedirs(assets_dir, exist_ok=True)

def draw_poneglyph(color):
    """Desenha um cubo minimalista estilizado como o Poneglyph do One Piece, com runas brilhantes."""
    img = Image.new('RGBA', (256, 256), color=(0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    
    # Pedra Negra Base (Rounded Cube)
    d.rounded_rectangle([16, 16, 240, 240], radius=24, fill=(35, 35, 35, 255))
    # Borda externa com a cor do estado (Verde, Azul, Vermelho)
    d.rounded_rectangle([16, 16, 240, 240], radius=24, outline=color, width=12)
    
    # Borda interna fina
    d.rounded_rectangle([40, 40, 216, 216], radius=12, outline=color, width=4)
    
    # Runas Antigas brilhantes esculpidas na pedra
    d.rectangle([70, 70, 186, 90], fill=color)
    d.rectangle([70, 110, 140, 130], fill=color)
    d.rectangle([70, 150, 186, 170], fill=color)
    d.ellipse([156, 106, 186, 136], fill=color)
    
    return img

# Verde Esmeralda (Online/Aguardando)
img_standby = draw_poneglyph((46, 204, 113, 255))

# Azul Oceano (Executando Backup/ZSTD)
img_progress = draw_poneglyph((52, 152, 219, 255))

# Vermelho Carmesim (Erro Crítico/Alerta Ransomware)
img_alert = draw_poneglyph((231, 76, 60, 255))

# Salvando no formato proprietário Windows .ICO empacotando múltiplos tamanhos (PE Bundle)
img_standby.save(os.path.join(assets_dir, "standby.ico"), format='ICO', sizes=[(256, 256), (64, 64), (32, 32)])
img_progress.save(os.path.join(assets_dir, "progress.ico"), format='ICO', sizes=[(256, 256), (64, 64), (32, 32)])
img_alert.save(os.path.join(assets_dir, "alert.ico"), format='ICO', sizes=[(256, 256), (64, 64), (32, 32)])

print("ATIVOS VISUAIS: Ícones estáticos Poneglyph (.ico) gerados fisicamente com sucesso!")
