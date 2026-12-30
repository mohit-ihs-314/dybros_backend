from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
import re
import math

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
    PageBreak,
)


BRAND_NAME = "DYABROS"
BRAND_ADDRESS = (
    "5/50, 4th Floor, Harnam Singh Dispensary Wali Gali, "
    "Karol Bagh, New Delhi 110005"
)
BRAND_PHONE = "+91 9887114263"
BRAND_EMAIL = "business@dyabros.com"

ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"

LOGO_PATH = ASSETS_DIR / "dyabros-logo.png"
LATIN_FONT_PATH = ASSETS_DIR / "ArialUnicode.ttf"
RUPEE_FONT_PATH = ASSETS_DIR / "NotoSansDevanagari.ttf"

if "ArialUnicode" not in pdfmetrics.getRegisteredFontNames():
    pdfmetrics.registerFont(TTFont("ArialUnicode", str(LATIN_FONT_PATH)))

if "RupeeFont" not in pdfmetrics.getRegisteredFontNames():
    pdfmetrics.registerFont(TTFont("RupeeFont", str(RUPEE_FONT_PATH)))


def generate_invoice_pdf(invoice):
    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice {invoice.get('invoice_number', '')}",
    )

    styles = getSampleStyleSheet()

    # Use embedded Unicode font throughout the invoice
    for style_name in styles.byName:
        styles[style_name].fontName = "ArialUnicode"

    styles.add(ParagraphStyle(
        name="Brand",
        parent=styles["Title"],
        fontName="ArialUnicode",
        fontSize=22,
        textColor=colors.HexColor("#F0441B"),
        alignment=0,
        spaceAfter=4,
    ))

    styles.add(ParagraphStyle(
        name="SmallText",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#666666"),
    ))

    styles.add(ParagraphStyle(
        name="RightHeading",
        parent=styles["Heading1"],
        alignment=TA_RIGHT,
        fontSize=19,
    ))

    styles.add(ParagraphStyle(
        name="CellText",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
    ))

    styles.add(ParagraphStyle(
        name="CellRight",
        parent=styles["Normal"],
        fontSize=8,
        alignment=TA_RIGHT,
    ))

    def safe(value):
        return escape(str(value if value not in (None, "") else "—"))

    def money(value):
        amount = f"{float(value or 0):,.2f}"
        return Paragraph(
            f'<font name="RupeeFont">₹</font>{amount}',
            styles["CellRight"]
        )

    story = []

    # Header with actual DYABROS logo
    logo = Image(str(LOGO_PATH), width=20 * mm, height=20 * mm)
    logo.hAlign = "LEFT"

    header = Table(
        [[
            logo,
            Paragraph("TAX INVOICE", styles["RightHeading"]),
        ]],
        colWidths=[85 * mm, 89 * mm],
    )

    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LINEBELOW", (0, 0), (-1, -1), 1.2, colors.black),
    ]))

    story.append(header)
    story.append(Spacer(1, 7 * mm))

    # Seller and buyer details
    seller = (
        f"<b>SOLD BY</b><br/><br/>"
        f"<b>{BRAND_NAME}</b><br/>"
        f"{safe(BRAND_ADDRESS)}<br/>"
        f"Phone: {safe(BRAND_PHONE)}<br/>"
        f"Email: {safe(BRAND_EMAIL)}"
    )

    buyer = (
        f"<b>BILLED TO</b><br/><br/>"
        f"<b>{safe(invoice.get('business_name'))}</b><br/>"
        f"{safe(invoice.get('contact_name'))}<br/>"
        f"{safe(invoice.get('address'))}<br/>"
        f"Phone: {safe(invoice.get('phone'))}<br/>"
        f"Email: {safe(invoice.get('email'))}<br/>"
        f"GSTIN: {safe(invoice.get('gst_number'))}"
    )

    parties = Table(
        [[
            Paragraph(seller, styles["SmallText"]),
            Paragraph(buyer, styles["SmallText"]),
        ]],
        colWidths=[87 * mm, 87 * mm],
    )

    parties.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))

    story.append(parties)
    story.append(Spacer(1, 5 * mm))

    # Invoice metadata
    invoice_date = invoice.get("invoice_date")
    if hasattr(invoice_date, "strftime"):
        invoice_date = invoice_date.strftime("%d %B %Y")

    metadata = [
        ["Invoice Number", "Invoice Date", "Order Number", "Payment Status"],
        [
            safe(invoice.get("invoice_number")),
            safe(invoice_date),
            safe(invoice.get("order_number")),
            safe(invoice.get("payment_status")),
        ],
    ]

    meta_table = Table(
        metadata,
        colWidths=[43.5 * mm] * 4,
    )

    meta_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F2F4F6")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#777777")),
        ("FONTNAME", (0, 0), (-1, -1), "ArialUnicode"),
        ("FONTSIZE", (0, 0), (-1, 0), 7),
        ("FONTSIZE", (0, 1), (-1, 1), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))

    story.append(meta_table)
    story.append(Spacer(1, 7 * mm))

    # Product rows
    item_data = [[
        "ITEM DESCRIPTION",
        "SKU",
        "QTY",
        "RATE",
        "TAXABLE",
    ]]

    for item in invoice.get("items", []):
        item_data.append([
            Paragraph(safe(item.get("name")), styles["CellText"]),
            Paragraph(safe(item.get("sku")), styles["CellText"]),
            str(item.get("quantity", 0)),
            money(item.get("price", 0)),
            money(item.get("line_total", 0)),
        ])

    items_table = Table(
        item_data,
        colWidths=[65 * mm, 43 * mm, 15 * mm, 25 * mm, 25 * mm],
        repeatRows=1,
    )

    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#151515")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "ArialUnicode"),
        ("FONTSIZE", (0, 0), (-1, 0), 7),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#DDE1E6")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))

    story.append(items_table)
    story.append(Spacer(1, 8 * mm))

    # Totals
    totals = [
        ["Taxable Amount", money(invoice.get("subtotal"))],
        [f"GST ({invoice.get('gst_rate', 18)}%)", money(invoice.get("gst"))],
        ["INVOICE TOTAL", money(invoice.get("total"))],
    ]

    totals_table = Table(
        totals,
        colWidths=[55 * mm, 35 * mm],
        hAlign="RIGHT",
    )

    totals_table.setStyle(TableStyle([
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("FONTNAME", (0, 0), (-1, -1), "ArialUnicode"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("LINEABOVE", (0, 2), (-1, 2), 1, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))

    story.append(totals_table)
    story.append(Spacer(1, 12 * mm))

    story.append(Paragraph(
        f"<b>Payment Status:</b> {safe(invoice.get('payment_status'))}",
        styles["Normal"],
    ))

    story.append(Spacer(1, 4 * mm))

    story.append(Paragraph(
        "This invoice was generated electronically by DYABROS.",
        styles["SmallText"],
    ))

    document.build(story)

    buffer.seek(0)
    return buffer

def consolidate_order_items(items):
    consolidated = {}

    for item in items:
        key = (
            str(item.get("product_id") or item.get("productId") or ""),
            str(item.get("sku") or "").strip().upper(),
            str(item.get("requested_model") or item.get("model") or "").strip().lower(),
            str(item.get("requested_variant") or item.get("variant") or "").strip().lower(),
        )

        if key not in consolidated:
            consolidated[key] = dict(item)
            continue

        existing = consolidated[key]

        for field in ("quantity", "requested_quantity",
                      "available_quantity", "pending_quantity"):
            existing[field] = (
                int(existing.get(field) or 0)
                + int(item.get(field) or 0)
            )

        # Keep the existing product price; do not add prices together.

    return list(consolidated.values())    


def generate_order_availability_pdf(order):
    """Create a dealer-facing stock availability snapshot for a submitted order.

    The requested product identity is displayed separately from the inventory
    product used for stock matching. This prevents a matched inventory variant
    (for example OLED) from being shown as the dealer's requested variant
    (for example Curve Incell).
    """
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Order Availability {order.get('order_number', '')}",
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="AvailabilityTitle",
        parent=styles["Title"],
        fontName="ArialUnicode",
        fontSize=18,
        leading=22,
        textColor=colors.HexColor("#172033"),
        alignment=TA_RIGHT,
        spaceAfter=2,
    ))
    styles.add(ParagraphStyle(
        name="AvailabilityMeta",
        parent=styles["Normal"],
        fontName="ArialUnicode",
        fontSize=8,
        leading=12,
        textColor=colors.HexColor("#667085"),
    ))
    styles.add(ParagraphStyle(
        name="AvailabilityProduct",
        parent=styles["Normal"],
        fontName="ArialUnicode",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#263244"),
    ))
    styles.add(ParagraphStyle(
        name="AvailabilitySmall",
        parent=styles["Normal"],
        fontName="ArialUnicode",
        fontSize=7,
        leading=10,
        textColor=colors.HexColor("#667085"),
    ))
    styles.add(ParagraphStyle(
        name="AvailabilityNote",
        parent=styles["Normal"],
        fontName="ArialUnicode",
        fontSize=8,
        leading=12,
        textColor=colors.HexColor("#7A4B00"),
    ))


    styles.add(ParagraphStyle(
        name="AvailabilitySection",
        parent=styles["Heading2"],
        fontName="ArialUnicode",
        fontSize=11,
        leading=15,
        textColor=colors.HexColor("#172033"),
        spaceAfter=5,
    ))

    styles.add(ParagraphStyle(
        name="AvailabilityMoney",
        parent=styles["Normal"],
        fontName="ArialUnicode",
        fontSize=8,
        leading=11,
        alignment=TA_RIGHT,
    ))


    def safe(value):
        return escape(str(value if value not in (None, "") else "—"))

    def first_non_empty(item, *keys):
        """Return the first non-empty value from the supplied item keys."""
        for key in keys:
            value = item.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
        return ""

    def requested_product_details(item):
        """Build the displayed identity from the dealer request, never from a
        different inventory variant used only as a stock/reference record.
        """
        requested_brand = first_non_empty(
            item, "requested_brand", "requestedBrand"
        )
        requested_model = first_non_empty(
            item, "requested_model", "requestedModel"
        )

        # The frontend currently sends requestedPartType and
        # requestedSubcategory. Older/newer API versions may use
        # requested_variant / requestedVariant instead.
        requested_variant = first_non_empty(
            item,
            "requested_variant",
            "requestedVariant",
            "requested_part_type",
            "requestedPartType",
            "requested_variant_name",
            "requestedVariantName",
        )
        requested_subcategory = first_non_empty(
            item,
            "requested_subcategory",
            "requestedSubcategory",
            "requested_part_subcategory",
            "requestedPartSubcategory",
        )

        requested_name = first_non_empty(
            item,
            "requested_name",
            "requestedName",
            "requested_product_name",
            "requestedProductName",
        )
        requested_sku = first_non_empty(
            item, "requested_sku", "requestedSku"
        )

        # Combine the requested type and subcategory without duplicating text.
        if requested_subcategory:
            if requested_subcategory.casefold() not in requested_variant.casefold():
                requested_variant = (
                    f"{requested_variant} {requested_subcategory}".strip()
                )
            elif not requested_variant:
                requested_variant = requested_subcategory

        if requested_name:
            display_name = requested_name
            if requested_variant and requested_variant.casefold() not in display_name.casefold():
                display_name = f"{display_name} {requested_variant}".strip()
        else:
            base_name = " ".join(
                value for value in (requested_brand, requested_model) if value
            ).strip()

            if not base_name:
                # Legacy orders may not contain requested identity fields.
                base_name = first_non_empty(item, "name") or "Unknown Product"

            display_name = base_name
            if requested_variant and requested_variant.casefold() not in display_name.casefold():
                display_name = f"{display_name} {requested_variant}".strip()

        has_requested_identity = bool(
            requested_name
            or requested_model
            or requested_brand
            or requested_variant
        )

        if requested_sku:
            display_sku = requested_sku
        elif has_requested_identity:
            # Never expose the matched inventory SKU as the requested SKU.
            slug = re.sub(
                r"[^a-z0-9]+",
                "-",
                display_name.lower()
            ).strip("-")
            display_sku = f"REQUEST-{slug}" if slug else "REQUESTED-PRODUCT"
        else:
            # Backward compatibility for orders created before requested
            # identity fields were introduced.
            display_sku = first_non_empty(item, "sku") or "—"

        return display_name, display_sku


    story = []
    if LOGO_PATH.exists():
        logo = Image(str(LOGO_PATH), width=20 * mm, height=20 * mm)
        logo.hAlign = "LEFT"
    else:
        logo = Paragraph(
            f"<b><font color='#F0441B'>{BRAND_NAME}</font></b>",
            styles["Heading1"]
        )

    heading = Paragraph("ORDER AVAILABILITY REPORT", styles["AvailabilityTitle"])
    header = Table([[logo, heading]], colWidths=[78 * mm, 96 * mm])
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, -1), 1, colors.HexColor("#D9DEE7")),
    ]))
    story.append(header)
    story.append(Spacer(1, 5 * mm))

    created_at = order.get("created_at")
    if hasattr(created_at, "strftime"):
        created_at = created_at.strftime("%d %B %Y, %I:%M %p UTC")

    dealer_block = (
        f"<b>Dealer / Business</b><br/>{safe(order.get('business_name'))}<br/>"
        f"{safe(order.get('contact_name'))} · {safe(order.get('phone'))}<br/>"
        f"{safe(order.get('address'))}"
    )
    order_block = (
        f"<b>Order Number</b><br/>{safe(order.get('order_number'))}<br/><br/>"
        f"<b>Order Date</b><br/>{safe(created_at)}<br/><br/>"
        f"<b>Order Status</b><br/>{safe(order.get('status', 'Awaiting Confirmation'))}"
    )
    meta = Table([
        [Paragraph(dealer_block, styles["AvailabilityMeta"]),
         Paragraph(order_block, styles["AvailabilityMeta"])],
    ], colWidths=[100 * mm, 74 * mm])
    meta.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F6F7F9")),
        ("BOX", (0, 0), (-1, -1), .5, colors.HexColor("#E2E6EC")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    story.append(meta)
    story.append(Spacer(1, 7 * mm))

    
    in_stock = []
    not_fully_available = []
    available_price_items = []

    for item in order.get("items", []):
        requested = int(
            item.get("requested_quantity", item.get("quantity", 0)) or 0
        )
        available = int(item.get("available_quantity", requested) or 0)
        pending = int(
            item.get("pending_quantity", max(0, requested - available)) or 0
        )

        display_name, display_sku = requested_product_details(item)

        row = {
            "name": display_name,
            "sku": display_sku,
            "requested": requested,
            "available": available,
            "pending": pending,
        }

        if pending <= 0 and available >= requested:
            in_stock.append(row)
        else:
            not_fully_available.append(row)

        # Include every product with available stock in the price summary.
        if available > 0:
            raw_price = item.get("price")
            has_price = raw_price is not None and str(raw_price).strip() != ""

            try:
                unit_price = float(raw_price) if has_price else None
                if unit_price is not None and (
                    unit_price < 0 or not math.isfinite(unit_price)
                ):
                    unit_price = None
            except (TypeError, ValueError):
                unit_price = None

            available_price_items.append({
                "name": display_name,
                "sku": display_sku,
                "quantity": available,
                "price": unit_price,
                "amount": (
                    round(available * unit_price, 2)
                    if unit_price is not None else None
                ),
            })



    
    def availability_panel(title, rows, header_color, empty_message):
        panel_data = [[
            Paragraph(f"<b>{safe(title)}</b>", styles["AvailabilityProduct"])
        ]]

        if not rows:
            panel_data.append([
                Paragraph(empty_message, styles["AvailabilitySmall"])
            ])

        for item in rows:
            panel_data.append([Paragraph(
                f"<b>{safe(item['name'])}</b><br/>"
                f"<font color='#667085'>SKU: {safe(item['sku'])}</font><br/>"
                f"Requested: <b>{item['requested']}</b> &nbsp; "
                f"Available: <b>{item['available']}</b> &nbsp; "
                f"Pending: <b>{item['pending']}</b>",
                styles["AvailabilityProduct"]
            )])

        panel = Table(panel_data, colWidths=[84 * mm])
        panel.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), header_color),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("BOX", (0, 0), (-1, -1), .6, colors.HexColor("#DDE2E8")),
            ("INNERGRID", (0, 1), (-1, -1), .35, colors.HexColor("#E6E9EE")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]))
        return panel


    def panel_pages(rows, title, header_color, empty_message, first_page_height):
        """Split a panel into page-sized chunks while keeping its own rows together."""
        chunks = []
        current_rows = []
        available_height = first_page_height

        items = rows if rows else [None]

        for item in items:
            candidate_rows = current_rows + ([item] if item is not None else [])
            candidate = availability_panel(
                title, candidate_rows, header_color, empty_message
            )
            _, height = candidate.wrap(84 * mm, available_height)

            if height > available_height and current_rows:
                chunks.append(availability_panel(
                    title, current_rows, header_color, empty_message
                ))
                current_rows = [item] if item is not None else []
                available_height = document.height - 12 * mm
            else:
                current_rows = candidate_rows

        if current_rows or not chunks:
            chunks.append(availability_panel(
                title, current_rows, header_color, empty_message
            ))

        return chunks


    # Calculate the space already used by the report header and order details.
    used_height = 0
    for flowable in story:
        _, flowable_height = flowable.wrap(document.width, document.height)
        used_height += flowable_height

    first_page_height = document.height - used_height - 8 * mm

    # If too little space remains, start the product panels on a fresh page.
    if first_page_height < 35 * mm:
        story.append(PageBreak())
        first_page_height = document.height - 12 * mm

    left_pages = panel_pages(
        in_stock,
        "IN STOCK",
        colors.HexColor("#23834A"),
        "No fully available products in this order.",
        first_page_height
    )

    right_pages = panel_pages(
        not_fully_available,
        "OUT OF STOCK / LIMITED STOCK",
        colors.HexColor("#C93636"),
        "All ordered products are available in the recorded stock snapshot.",
        first_page_height
    )

    # Keep both panels side by side; each column can finish independently.
    total_pages = max(len(left_pages), len(right_pages))

    for page_index in range(total_pages):
        if page_index > 0:
            story.append(PageBreak())

        left_panel = (
            left_pages[page_index]
            if page_index < len(left_pages)
            else Spacer(1, 0)
        )

        right_panel = (
            right_pages[page_index]
            if page_index < len(right_pages)
            else Spacer(1, 0)
        )

        columns = Table(
            [[left_panel, right_panel]],
            colWidths=[87 * mm, 87 * mm]
        )
        columns.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))

        story.append(columns)

    
    story.append(Spacer(1, 7 * mm))

    # ---------------------------------------------------------
    # AVAILABLE PRODUCTS - PRICE SUMMARY
    # ---------------------------------------------------------

    story.append(Paragraph(
        "AVAILABLE PRODUCTS - PRICE SUMMARY",
        styles["AvailabilitySection"],
    ))

    def availability_money(value):
        if value is None:
            return Paragraph(
                "Pending quote",
                styles["AvailabilitySmall"],
            )

        formatted = f"{value:,.2f}"
        return Paragraph(
            f'<font name="RupeeFont">₹</font>{formatted}',
            styles["AvailabilityMoney"],
        )

    price_data = [[
        "PRODUCT",
        "SKU",
        "AVAILABLE QTY",
        "UNIT PRICE",
        "AMOUNT",
    ]]

    grand_total = 0.0
    priced_quantity = 0
    unpriced_count = 0

    for item in available_price_items:
        price_data.append([
            Paragraph(
                f"<b>{safe(item['name'])}</b>",
                styles["AvailabilityProduct"],
            ),
            Paragraph(
                safe(item["sku"]),
                styles["AvailabilitySmall"],
            ),
            str(item["quantity"]),
            availability_money(item["price"]),
            availability_money(item["amount"]),
        ])

        if item["amount"] is not None:
            grand_total += item["amount"]
            priced_quantity += item["quantity"]
        else:
            unpriced_count += 1

    if not available_price_items:
        price_data.append([
            Paragraph(
                "No products currently available.",
                styles["AvailabilitySmall"],
            ),
            "",
            "",
            "",
            "",
        ])

    price_data.append([
        Paragraph("<b>GRAND TOTAL</b>", styles["AvailabilityProduct"]),
        "",
        str(priced_quantity),
        "",
        availability_money(round(grand_total, 2)),
    ])

    price_table = Table(
        price_data,
        colWidths=[
            58 * mm,
            34 * mm,
            25 * mm,
            27 * mm,
            30 * mm,
        ],
        repeatRows=1,
        hAlign="LEFT",
    )

    price_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#151515")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "ArialUnicode"),
        ("FONTSIZE", (0, 0), (-1, 0), 7),
        ("GRID", (0, 0), (-1, -2), 0.4, colors.HexColor("#DDE1E6")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F2F4F6")),
        ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#172033")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))

    story.append(price_table)

    if unpriced_count:
        story.append(Spacer(1, 2 * mm))
        story.append(Paragraph(
            f"{unpriced_count} available product(s) have no assigned price. "
            "These are excluded from the grand total until quoted.",
            styles["AvailabilitySmall"],
        ))

    story.append(Spacer(1, 7 * mm))


    disclaimer = (
        "<b>Important:</b> This report shows the inventory snapshot captured when "
        "the order was submitted. It is not a tax invoice, proof of payment, "
        "admin approval, or a guarantee that stock has been reserved. Final "
        "availability and supply are subject to DYABROS admin confirmation."
    )
    note = Table(
        [[Paragraph(disclaimer, styles["AvailabilityNote"])]],
        colWidths=[174 * mm]
    )
    note.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7E6")),
        ("BOX", (0, 0), (-1, -1), .5, colors.HexColor("#F2D49A")),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(note)
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(
        f"Generated electronically by {BRAND_NAME} · "
        f"{safe(BRAND_PHONE)} · {safe(BRAND_EMAIL)}",
        styles["AvailabilitySmall"],
    ))

    document.build(story)
    buffer.seek(0)
    return buffer
