"""Логотип орла с противофазным парением."""
from __future__ import annotations
from math import pi, sin
from itertools import islice
from PIL import Image, ImageDraw, ImageSequence
from core.paths import ASSETS


def frame(phase: float, size: tuple[int, int] = (160, 120)) -> Image.Image:
    """Три слоя оперения на крыло, суперсэмплинг 3×."""
    img = Image.new("RGBA", (480, 360))
    pen = ImageDraw.Draw(img)
    flap = sin(phase)
    drift = 2.5 * flap
    def poly(points: list[tuple[float, float]], color: str | tuple[str, str], side: int=1) -> None:
        pen.polygon([(round((80 + side*x)*3), round((y+drift)*3)) for x,y in points], fill=color)
    for side in (-1, 1):
        elbow = 45 - 18*flap
        tip = 39 - 30*sin(phase-.5)
        for j in reversed(range(6)):
            x = 78 - j*5.6
            y = tip+j*(6.4+flap)
            poly([(7,55), (36,elbow+3*j), (x,y), (x-7,y+10), (28,elbow+21), (10,78)],
                 ("#7DEBFF","#3BD5F1","#2AB4E5","#2497D7","#2076B9","#18518B")[j],side)
        poly([(6,55),(36,elbow),(78,tip),(37,elbow+9),(13,72)],"#38BDF8",side)
        poly([(9,55),(36,elbow),(30,elbow+12),(12,68)],"#92F4FA",side)
        poly([(0,71),(13,99),(4,95),(0,106)],"#2299CF",side)
        poly([(0,48),(16,55),(10,77),(0,95)],"#22D3EE" if side==1 else "#238FC7",side)
    poly([(-13,56),(-9,41),(0,36),(11,39),(15,45),(8,46),(1,62),(-5,57),(-6,64)],"#E1FAFF")
    poly([(6,45),(16,43),(20,48),(14,53),(15,48),(5,49)],"#57E3E4")
    poly([(0,41),(9,42),(6,45)],"#0B2844")
    return img.resize(size,Image.Resampling.LANCZOS)


def frames(size: tuple[int, int]=(160,120)) -> list[Image.Image]:
    """Внешний GIF ограничен по числу кадров."""
    try:
        with Image.open(ASSETS/"eagle_splash.gif") as im:
            if im.width*im.height > 4_000_000:
                raise ValueError
            result = [f.convert("RGBA").resize(size,Image.Resampling.LANCZOS) for f in islice(ImageSequence.Iterator(im),180)]
            if result:
                return result
    except Exception:
        return [frame(2*pi*i/36,size) for i in range(36)]
    return [frame(2*pi*i/36,size) for i in range(36)]


def opaque(image: Image.Image, background: str) -> Image.Image:
    """Сводить альфа-канал в Pillow, чтобы Tk заменял весь прямоугольник кадра."""
    result = Image.new("RGB",image.size,background)
    result.paste(image,(0,0),image.getchannel("A"))
    return result
