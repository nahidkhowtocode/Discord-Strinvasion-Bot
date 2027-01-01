"""Vẽ thẻ thành viên bằng Pillow."""
import io, os, unicodedata
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
GOLD, INK, GREY, PAPER = (178, 134, 11), (40, 28, 16), (120, 105, 85), (250, 244, 228)
CARD_RADIUS = 50    # độ bo góc của cả thẻ
AVATAR_RADIUS = 55  # độ bo góc ảnh đại diện (125 = tròn hẳn)

def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(os.path.join(HERE, name), size)

def fit(draw, text, f, width):
    text = unicodedata.normalize("NFKC", text)  # đổi chữ "kiểu" về chữ thường
    if draw.textlength(text, font=f) <= width:
        return text
    while text and draw.textlength(text + "…", font=f) > width:
        text = text[:-1]
    return text + "…"

def load(data, size):
    try:
        return ImageOps.fit(Image.open(io.BytesIO(data)).convert("RGBA"), size)
    except Exception:  # thiếu ảnh hoặc ảnh lỗi
        return None

def render(server, name, avatar, fields, roles, extra=0, rank=None):
    """fields: [(nhãn, giá trị)] · roles: [(tên, màu RGB, bytes icon hoặc None)]"""
    img = Image.new("RGB", (1000, 630), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 1000, 120), fill=(110, 20, 20))
    d.rectangle((0, 120, 1000, 128), fill=GOLD)
    d.rounded_rectangle((8, 8, 991, 621), radius=CARD_RADIUS - 8, outline=GOLD, width=4)
    d.text((500, 45), fit(d, server.upper(), font(34, True), 920), font=font(34, True), fill=(245, 215, 130), anchor="mm")
    d.text((500, 90), "THẺ CĂN CƯỚC THÀNH VIÊN", font=font(26), fill="white", anchor="mm")

    pic = load(avatar, (250, 250))
    if pic:
        mask = Image.new("L", (1000, 1000), 0)  # vẽ lớn rồi thu nhỏ để viền mịn
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 999, 999), radius=AVATAR_RADIUS * 4, fill=255)
        mask = mask.resize((250, 250), Image.LANCZOS)
        # giữ cả phần trong suốt sẵn có của avatar
        img.paste(pic, (45, 165), ImageChops.multiply(mask, pic.getchannel("A")))
    d.rounded_rectangle((40, 160, 299, 419), radius=AVATAR_RADIUS + 5, outline=GOLD, width=5)

    # Huy hiệu rank: (tên vai trò, bytes ảnh) của vai trò cao nhất có ảnh
    badge = load(rank[1], (180, 180)) if rank else None
    if badge:
        img.paste(badge, (775, 160), badge)
        d.text((865, 368), fit(d, rank[0], font(22, True), 210), font=font(22, True), fill=GOLD, anchor="mm")
    width = 420 if badge else 620

    d.text((335, 148), "Họ và tên", font=font(18), fill=GREY)
    size = 38
    while size > 24 and d.textlength(name, font=font(size, True)) > width:  # tên dài thì thu nhỏ chữ
        size -= 2
    d.text((335, 172), fit(d, name, font(size, True), width), font=font(size, True), fill=INK)
    spots = [(335, 236), (335, 301), (550, 301), (335, 366)]
    for (label, value), (x, y), w in zip(fields, spots, (420, 205, 205, 420)):
        d.text((x, y), label, font=font(18), fill=GREY)
        d.text((x, y + 24), fit(d, value, font(22, True), w), font=font(22, True), fill=INK)

    d.line((40, 438, 960, 438), fill=GOLD, width=2)
    title = "Vai trò" + (f" (còn {extra} vai trò khác)" if extra else "")
    d.text((40, 448), title, font=font(19), fill=GREY)
    if not roles:
        d.text((40, 485), "Chưa có", font=font(22), fill=INK)
    for n, (role, color, icon) in enumerate(roles[:8]):
        x, y = 40 + (n % 2) * 465, 480 + (n // 2) * 34
        pic = load(icon, (28, 28)) if icon else None
        if pic:
            img.paste(pic, (x, y), pic)
        else:  # vai trò không có ảnh: chấm màu
            d.ellipse((x + 7, y + 7, x + 21, y + 21), fill=color)
        d.text((x + 38, y + 14), fit(d, role, font(22), 400), font=font(22), fill=INK, anchor="lm")

    # bo góc cả thẻ, phần ngoài góc trong suốt
    mask = Image.new("L", (2000, 1260), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 1999, 1259), radius=CARD_RADIUS * 2, fill=255)
    img = img.convert("RGBA")
    img.putalpha(mask.resize((1000, 630), Image.LANCZOS))

    out = io.BytesIO()
    img.save(out, "PNG")
    out.seek(0)
    return out
