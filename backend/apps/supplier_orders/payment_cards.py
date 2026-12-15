from supplier_orders.currency import product_purchase_amount
"""Deterministic payment PNGs built from order data and the original QR image."""
import io
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont, ImageOps
from rest_framework.exceptions import ValidationError


def payment_amount(order):
    if order.amount_cny is not None:
        return order.amount_cny
    total = Decimal('0')
    for item in order.items.select_related('product'):
        price = item.unit_price_cny if item.unit_price_cny is not None else product_purchase_amount(item.product, order)
        total += (price or Decimal('0')) * item.quantity
    return total.quantize(Decimal('0.01'))


def payment_qr_bytes(order):
    field = order.supplier.qr_code_image or order.payment_details_qr
    if not field:
        raise ValidationError({'detail': 'Add a payment QR code before preparing payment.'})
    try:
        with field.open('rb') as source:
            raw = source.read(10 * 1024 * 1024 + 1)
        if len(raw) > 10 * 1024 * 1024:
            raise ValueError()
        with Image.open(io.BytesIO(raw)) as original:
            if original.width * original.height > 16_000_000:
                raise ValueError()
            picture = ImageOps.exif_transpose(original).convert('RGBA')
            white = Image.new('RGB', picture.size, 'white')
            white.paste(picture, mask=picture.getchannel('A'))
            output = io.BytesIO()
            white.save(output, format='PNG', optimize=True)
            return output.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError({'detail': 'Unable to read the payment QR image.'}) from None


def _font_path():
    configured = getattr(settings, 'PAYMENT_CARD_FONT', None)
    candidates = [configured, 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyh.ttf',
                  '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
                  '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 'C:/Windows/Fonts/arial.ttf']
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise ValidationError({'detail': 'A payment card font is not installed on the server.'})


def build_payment_card(order_number, supplier_name, amount_cny, qr_bytes, purpose='full', deposit_cny=Decimal('0'), order_total_cny=None, currency_code='CNY'):
    path = _font_path()
    font = lambda size: ImageFont.truetype(path, size)
    body, label, title, amount_font = font(32), font(22), font(46), font(60)
    width, margin = 860, 56
    image = Image.new('RGB', (width, 2600), 'white')
    draw = ImageDraw.Draw(image)
    ink, muted, accent = '#172b4d', '#627084', '#176b62'
    cjk = any(key in path.lower() for key in ('msyh', 'cjk'))
    def line(text, y, selected_font, color=ink):
        draw.text((margin, y), text, font=selected_font, fill=color)
    def wrap(text, selected_font, max_width):
        lines, current = [], ''
        for char in text:
            if draw.textlength(current + char, font=selected_font) > max_width and current:
                lines.append(current)
                current = ''
            current += char
        if current:
            lines.append(current)
        return lines
    y = 40
    line('ORDER / 订单' if cjk else 'ORDER', y, label, muted)
    y += 37
    for text in wrap(f'#{order_number}', title, width - 2 * margin):
        line(text, y, title)
        y += 58
    y += 10
    draw.line((margin, y, width - margin, y), fill='#e0e6ed', width=2)
    y += 28
    amount_label = {'prepayment':('PREPAYMENT / 预付款' if cjk else 'PREPAYMENT'),
                    'balance':('FINAL PAYMENT / 尾款' if cjk else 'FINAL PAYMENT')}.get(purpose,'AMOUNT / 金额' if cjk else 'AMOUNT')
    line(amount_label, y, label, muted)
    y += 35
    amount_text = f'{currency_code} {amount_cny:,.2f}'
    while draw.textlength(amount_text, font=amount_font) > width - 2 * margin:
        amount_font = font(amount_font.size - 2)
    line(amount_text, y, amount_font, accent)
    y += 100
    if deposit_cny:
        line(f'Order total: {currency_code} {order_total_cny:,.2f}', y, label, muted)
        y += 35
        line(f'Deposit applied: {currency_code} {deposit_cny:,.2f}', y, label, muted)
        y += 45
    # Keep the entire source image, its aspect ratio and a generous white border.
    qr = Image.open(io.BytesIO(qr_bytes)).convert('RGB')
    scale = min(700 / qr.width, 740 / qr.height)
    qr = qr.resize((max(1, round(qr.width * scale)), max(1, round(qr.height * scale))), Image.Resampling.NEAREST)
    box_width, box_height = max(qr.width + 48, 400), qr.height + 48
    box_x = (width - box_width) // 2
    draw.rounded_rectangle((box_x, y, box_x + box_width, y + box_height), radius=12, outline='#d9e1e8', width=2)
    image.paste(qr, ((width - qr.width) // 2, y + 24))
    y += box_height + 24
    footer = 'Payment QR / 付款二维码' if cjk else 'Payment QR'
    footer_width = draw.textlength(footer, font=label)
    draw.text(((width - footer_width) // 2, y), footer, font=label, fill=muted)
    image = image.crop((0, 0, width, min(y + 70, image.height)))
    output = io.BytesIO()
    image.save(output, format='PNG', optimize=True)
    return output.getvalue()
