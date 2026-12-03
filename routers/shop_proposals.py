"""
Shop & Public Proposal Generator Router:
Powers the public storefront (e.g., shop.dapros.serphawk.in or /shop) where customers can browse
services, build a live proposal cart, and generate a discussion proposal URL.
Automatically creates an entry in the CRM under Leads and Proposals.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlmodel import Session, select
from typing import Optional, List, Dict, Any
from datetime import datetime
import re
import secrets
import urllib.parse
import uuid

from database import (
    get_session,
    Lead,
    Contact,
    Proposal,
    SalesOrder,
    InventoryItem,
    InventorySupplier,
    ActivityLog,
    Notification,
    TenantDomain,
    _utcnow
)
from modules import company_domains as domains, tenant_settings
from modules.tenant_scope import current_tenant_id, platform_management_write, using_tenant
from routers.inventory_pulpos import record_stock_movement, stock_status_label
from database import Tenant

router = APIRouter(prefix="/shop", tags=["Storefront Proposals"])

DEFAULT_STORE_SERVICES = [
    {
        "id": 101,
        "name": "Enterprise SEO & Growth Retainer",
        "category": "SEO & Growth",
        "unit_price": 2499.0,
        "unit": "month",
        "description": "Comprehensive technical SEO, keyword research, competitor gap analysis, and monthly executive ranking reporting.",
        "photo_url": "https://images.unsplash.com/photo-1460925895917-afdab827c52f?auto=format&fit=crop&w=600&q=80",
        "badge": "Popular"
    },
    {
        "id": 102,
        "name": "360° AI Market Intelligence & Competitor Audit",
        "category": "AI Intelligence",
        "unit_price": 999.0,
        "unit": "audit",
        "description": "Complete scan of competitor rankings, backlinks, SWOT analysis, and custom AI pitch angle generation.",
        "photo_url": "https://images.unsplash.com/photo-1551288049-bebda4e38f71?auto=format&fit=crop&w=600&q=80",
        "badge": "AI Powered"
    },
    {
        "id": 103,
        "name": "Autonomous AI Voice Agent Setup",
        "category": "Automation",
        "unit_price": 1499.0,
        "unit": "setup",
        "description": "Configured interactive AI voice caller for incoming lead triage, appointment booking, and automated follow-ups.",
        "photo_url": "https://images.unsplash.com/photo-1589254065878-42c9da997008?auto=format&fit=crop&w=600&q=80",
        "badge": "High Conversion"
    },
    {
        "id": 104,
        "name": "Local Map Pack & GMB Domination",
        "category": "Local SEO",
        "unit_price": 799.0,
        "unit": "month",
        "description": "Google Business Profile citation building, geo-tagged reviews strategy, and localized rank acceleration.",
        "photo_url": "https://images.unsplash.com/photo-1524661135-423995f22d0b?auto=format&fit=crop&w=600&q=80",
        "badge": "Local Pack"
    },
    {
        "id": 105,
        "name": "Multi-Tenant CRM Implementation & Training",
        "category": "CRM Systems",
        "unit_price": 1999.0,
        "unit": "package",
        "description": "Full setup of custom pipelines, email sync, role-based access, and 1-on-1 team onboarding sessions.",
        "photo_url": "https://images.unsplash.com/photo-1552664730-d307ca884978?auto=format&fit=crop&w=600&q=80",
        "badge": "Enterprise"
    },
    {
        "id": 106,
        "name": "High-Authority Domain Authority Backlinks (Pack of 10)",
        "category": "SEO & Growth",
        "unit_price": 1200.0,
        "unit": "pack",
        "description": "DA 50+ contextual editorial placements with permanent do-follow links on niche relevant industry sites.",
        "photo_url": "https://images.unsplash.com/photo-1557804506-669a67965ba0?auto=format&fit=crop&w=600&q=80",
        "badge": "Guaranteed"
    }
]


def _slugify_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


def _resolve_storefront_tenant_id(session: Session, store: Optional[str] = None) -> int:
    """Resolve storefront tenant from explicit ?store=<slug|id>, company subdomain context, or session."""
    if store and store.strip():
        clean = store.strip().lower()
        dom = session.exec(
            select(TenantDomain)
            .where(TenantDomain.slug == clean, TenantDomain.retired == False)
            .execution_options(skip_tenant=True)
        ).first()
        if dom:
            return dom.tenant_id
        if clean.isdigit():
            t = session.exec(
                select(Tenant).where(Tenant.id == int(clean)).execution_options(skip_tenant=True)
            ).first()
            if t and t.id:
                return t.id
        all_tenants = session.exec(select(Tenant).execution_options(skip_tenant=True)).all()
        for t in all_tenants:
            if t.id and (
                _slugify_name(t.business_name or "") == clean
                or _slugify_name(t.name or "") == clean
            ):
                return t.id
        raise HTTPException(status_code=404, detail="Storefront not found")

    company = domains.request_company.get()
    if company and company.get("tenant_id"):
        return int(company["tenant_id"])

    tid = current_tenant_id.get()
    if tid and tid >= 1:
        return int(tid)

    first_t = session.exec(select(Tenant).execution_options(skip_tenant=True)).first()
    return int(first_t.id) if (first_t and first_t.id) else 1


def _build_storefront_item(
    it: InventoryItem,
    default_currency: str,
    supplier_cost_by_item: Dict[int, float],
) -> Dict[str, Any]:
    cur_stock = float(it.current_stock or 0)
    min_stock = float(it.min_stock or 0)
    st_label = stock_status_label(cur_stock, min_stock)

    tag_price: Optional[float] = None
    tag_badge: Optional[str] = None
    clean_tags: List[str] = []
    for t in (it.tags or []):
        if not isinstance(t, str):
            continue
        if t.startswith("price:"):
            try:
                pv = float(t.split(":", 1)[1])
                if pv > 0:
                    tag_price = pv
            except Exception:
                pass
        elif t.startswith("badge:"):
            tag_badge = t.split(":", 1)[1].strip()
        elif t != "shop:active":
            clean_tags.append(t)

    sell_price = float(it.selling_price or 0)
    unit_price = (
        sell_price
        if sell_price > 0
        else (
            tag_price
            if (tag_price is not None and tag_price > 0)
            else (supplier_cost_by_item.get(it.id or 0) or float(it.cost_price or 0))
        )
    )
    if tag_price is not None and tag_price > 0 and sell_price <= 0:
        unit_price = tag_price

    if cur_stock <= 0:
        badge = "Out of Stock"
    elif st_label == "Low Stock" and (not tag_badge or tag_badge == "In Stock"):
        badge = "Low Stock"
    else:
        badge = tag_badge or "In Stock"

    return {
        "id": it.id,
        "code": it.code,
        "name": it.name,
        "brand": it.brand or None,
        "barcode": it.barcode or None,
        "category": it.category or "General",
        "unit_price": round(float(unit_price or 0), 2),
        "tax_rate": float(it.tax_rate or 0),
        "currency": it.currency or default_currency or "USD",
        "unit": it.unit or "pcs",
        "current_stock": cur_stock,
        "min_stock": min_stock,
        "in_stock": cur_stock > 0,
        "stock_status": st_label,
        "description": it.description or "",
        "photo_url": it.photo_url or None,
        "badge": badge,
        "variants": it.variants or [],
        "tags": clean_tags,
        "updated_at": it.updated_at.isoformat() if it.updated_at else None,
    }


@router.get("/storefront")
def get_public_storefront(
    store: Optional[str] = Query(default=None, description="Optional store slug or tenant id"),
    session: Session = Depends(get_session),
):
    """Live-synced public online storefront for sharing via WhatsApp, Instagram, or websites.
    Returns only active Inventory items explicitly marked 'Publish to Storefront' (shop:active)
    with real-time stock quantities and tenant branding."""
    tenant_id = _resolve_storefront_tenant_id(session, store)
    with using_tenant(tenant_id):
        tenant = session.exec(
            select(Tenant).where(Tenant.id == tenant_id).execution_options(skip_tenant=True)
        ).first()
        dom = session.exec(
            select(TenantDomain)
            .where(TenantDomain.tenant_id == tenant_id, TenantDomain.retired == False)
            .execution_options(skip_tenant=True)
        ).first()
        settings = tenant_settings.get_settings(tenant_id, use_cache=False)

        enabled = settings.get("storefront_enabled")
        if enabled is False:
            raise HTTPException(status_code=404, detail="This storefront is currently offline.")

        show_oos = settings.get("storefront_show_out_of_stock")
        if show_oos is None:
            show_oos = True

        default_currency = settings.get("default_currency") or "USD"
        brand_name = (
            settings.get("brand_name")
            or (tenant.business_name if tenant else None)
            or (tenant.name if tenant else None)
            or "Online Store"
        )
        slug = (dom.slug if dom else None) or _slugify_name(brand_name) or str(tenant_id)

        inv_items = session.exec(
            select(InventoryItem).order_by(InventoryItem.created_at.desc())
        ).all()
        suppliers = session.exec(select(InventorySupplier)).all()
        supplier_cost_by_item: Dict[int, float] = {}
        for s in suppliers:
            if s.unit_cost and s.unit_cost > 0:
                if s.is_preferred or s.item_id not in supplier_cost_by_item:
                    supplier_cost_by_item[s.item_id] = float(s.unit_cost)

        published_items: List[Dict[str, Any]] = []
        for it in inv_items:
            if (it.status or "Active") != "Active":
                continue
            if "shop:active" not in (it.tags or []):
                continue
            cur_stock = float(it.current_stock or 0)
            if not show_oos and cur_stock <= 0:
                continue
            published_items.append(_build_storefront_item(it, default_currency, supplier_cost_by_item))

        categories = sorted({i["category"] for i in published_items if i.get("category")})

        return {
            "store": {
                "tenant_id": tenant_id,
                "slug": slug,
                "title": settings.get("storefront_title") or brand_name,
                "tagline": settings.get("storefront_tagline") or settings.get("brand_tagline") or "Browse live inventory & order online or via WhatsApp.",
                "brand_name": brand_name,
                "logo_url": settings.get("brand_logo_url") or None,
                "primary_color": settings.get("primary_color") or "#2563eb",
                "whatsapp_number": re.sub(r"[^\d+]", "", settings.get("storefront_whatsapp") or settings.get("contact_phone") or ""),
                "instagram": settings.get("storefront_instagram") or None,
                "website_url": settings.get("website_url") or None,
                "support_email": settings.get("support_email") or settings.get("contact_email") or None,
                "address": settings.get("contact_address") or None,
                "currency": default_currency,
                "show_out_of_stock": bool(show_oos),
            },
            "items": published_items,
            "categories": categories,
            "total": len(published_items),
            "synced_at": _utcnow().isoformat(),
        }


class StorefrontCheckoutLine(BaseModel):
    id: int
    quantity: float = Field(gt=0)
    variant_sku: Optional[str] = None
    variant_name: Optional[str] = None


class StorefrontCheckoutRequest(BaseModel):
    store: Optional[str] = None
    customer_name: str = Field(min_length=1, max_length=200)
    email: Optional[str] = None
    phone: Optional[str] = None
    company_name: Optional[str] = None
    delivery_address: Optional[str] = None
    notes: Optional[str] = None
    items: List[StorefrontCheckoutLine]
    idempotency_key: Optional[str] = None


@router.post("/checkout")
def checkout_public_storefront(
    body: StorefrontCheckoutRequest,
    session: Session = Depends(get_session),
):
    """Places a live customer order from the public storefront:
    1) Verifies item availability & real-time stock,
    2) Atomically deducts stock via StockMovement (SALE_OUT),
    3) Creates/updates CRM Lead & Contact,
    4) Creates a SalesOrder visible in /orders, and returns a WhatsApp summary link."""
    if not body.items:
        raise HTTPException(status_code=400, detail="Your cart is empty.")
    clean_email = (body.email or "").strip().lower()
    clean_phone = (body.phone or "").strip()
    if not clean_email and not clean_phone:
        raise HTTPException(status_code=400, detail="Please provide a phone number or email address.")

    tenant_id = _resolve_storefront_tenant_id(session, body.store)
    token_write = platform_management_write.set(True)
    try:
        with using_tenant(tenant_id):
            settings = tenant_settings.get_settings(tenant_id, use_cache=False)
            if settings.get("storefront_enabled") is False:
                raise HTTPException(status_code=403, detail="This storefront is currently offline.")

            default_currency = settings.get("default_currency") or "USD"
            suppliers = session.exec(select(InventorySupplier)).all()
            supplier_cost_by_item: Dict[int, float] = {}
            for s in suppliers:
                if s.unit_cost and s.unit_cost > 0:
                    if s.is_preferred or s.item_id not in supplier_cost_by_item:
                        supplier_cost_by_item[s.item_id] = float(s.unit_cost)

            existing_so_count = len(session.exec(select(SalesOrder)).all()) + 1
            order_number = f"SO-{existing_so_count:05d}-{secrets.token_hex(2).upper()}"

            line_summaries: List[Dict[str, Any]] = []
            subtotal = 0.0
            total_tax = 0.0
            order_currency = default_currency

            # Validate stock first and deduct atomically
            for idx, line in enumerate(body.items):
                item = session.get(InventoryItem, line.id)
                if not item or item.tenant_id != tenant_id or "shop:active" not in (item.tags or []) or (item.status or "Active") != "Active":
                    raise HTTPException(status_code=404, detail=f"Product #{line.id} is no longer available.")

                avail = float(item.current_stock or 0)
                qty = float(line.quantity)
                if avail <= 0:
                    raise HTTPException(status_code=400, detail=f"'{item.name}' is currently out of stock.")
                if qty > avail + 1e-9:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Only {avail:g} {item.unit or 'pcs'} of '{item.name}' available in stock.",
                    )

                sf_dict = _build_storefront_item(item, default_currency, supplier_cost_by_item)
                unit_price = float(sf_dict["unit_price"] or 0)
                if line.variant_sku and item.variants:
                    matched_var = next((v for v in item.variants if v.get("sku") == line.variant_sku), None)
                    if matched_var and float(matched_var.get("selling_price") or 0) > 0:
                        unit_price = float(matched_var["selling_price"])

                order_currency = sf_dict["currency"] or order_currency
                line_sub = round(qty * unit_price, 2)
                line_tax = round(line_sub * (float(item.tax_rate or 0) / 100.0), 2)
                subtotal += line_sub
                total_tax += line_tax

                idem = (
                    f"{body.idempotency_key}-{item.id}-{idx}"
                    if body.idempotency_key
                    else f"sf-{order_number}-{item.id}-{idx}"
                )
                record_stock_movement(
                    session,
                    item=item,
                    movement_type="SALE_OUT",
                    quantity=qty,
                    reason=f"Online Storefront Order {order_number} ({body.customer_name.strip()})",
                    reference_id=order_number,
                    reference_type="STOREFRONT_ORDER",
                    idempotency_key=idem,
                )

                variant_suffix = f" [{line.variant_name or line.variant_sku}]" if (line.variant_name or line.variant_sku) else ""
                line_summaries.append({
                    "id": item.id,
                    "code": item.code,
                    "name": f"{item.name}{variant_suffix}",
                    "unit": item.unit or "pcs",
                    "quantity": qty,
                    "unit_price": unit_price,
                    "tax_amount": line_tax,
                    "line_total": round(line_sub + line_tax, 2),
                    "remaining_stock": float(item.current_stock or 0),
                })

            grand_total = round(subtotal + total_tax, 2)
            customer_name = body.customer_name.strip()
            company_label = (body.company_name or "").strip() or customer_name

            # Create or update CRM Lead
            lead = None
            if clean_email:
                lead = session.exec(select(Lead).where(func.lower(Lead.email) == clean_email)).first()
            if not lead and clean_phone:
                lead = session.exec(select(Lead).where(Lead.phone == clean_phone)).first()

            items_text = "\n".join(
                f"- {li['name']} ({li['code']}): {li['quantity']:g} {li['unit']} × {order_currency} {li['unit_price']:.2f} = {order_currency} {li['line_total']:.2f}"
                for li in line_summaries
            )
            order_notes_block = (
                f"Online Storefront Order {order_number}\n"
                f"Customer: {customer_name}"
                + (f" ({body.company_name.strip()})" if body.company_name and body.company_name.strip() else "")
                + (f"\nPhone: {clean_phone}" if clean_phone else "")
                + (f"\nEmail: {clean_email}" if clean_email else "")
                + (f"\nDelivery Address: {body.delivery_address.strip()}" if body.delivery_address and body.delivery_address.strip() else "")
                + (f"\nNotes: {body.notes.strip()}" if body.notes and body.notes.strip() else "")
                + f"\n\nItems:\n{items_text}\nSubtotal: {order_currency} {subtotal:.2f} | Tax: {order_currency} {total_tax:.2f} | Total: {order_currency} {grand_total:.2f}"
            )

            if not lead:
                lead = Lead(
                    tenant_id=tenant_id,
                    company_name=company_label,
                    email=clean_email or None,
                    phone=clean_phone or None,
                    source="Public Storefront",
                    status="Order Placed",
                    deal_value=grand_total,
                    notes=order_notes_block,
                    custom_fields={
                        "channel": "Public Storefront",
                        "last_order_number": order_number,
                        "delivery_address": (body.delivery_address or "").strip(),
                    },
                )
                session.add(lead)
                session.flush()

                c_parts = customer_name.split(" ", 1)
                session.add(Contact(
                    tenant_id=tenant_id,
                    lead_id=lead.id,
                    first_name=c_parts[0],
                    last_name=c_parts[1] if len(c_parts) > 1 else "",
                    full_name=customer_name,
                    email=clean_email or None,
                    mobile_number=clean_phone or None,
                    designation="Online Customer",
                ))
            else:
                lead.deal_value = round(float(lead.deal_value or 0) + grand_total, 2)
                lead.notes = ((lead.notes or "") + f"\n\n{order_notes_block}").strip()
                session.add(lead)
                session.flush()

            sales_order = SalesOrder(
                tenant_id=tenant_id,
                order_number=order_number,
                lead_id=lead.id,
                status="Sent",
                grand_total=grand_total,
                currency=order_currency,
                notes=order_notes_block,
            )
            session.add(sales_order)
            session.flush()

            session.add(ActivityLog(
                tenant_id=tenant_id,
                action="Storefront Order Placed",
                method="PUBLIC_STOREFRONT",
                content=f"Order {order_number} placed by {customer_name} for {order_currency} {grand_total:,.2f} ({len(line_summaries)} item(s); stock auto-deducted).",
                leadId=lead.id,
                createdAt=_utcnow(),
            ))

            session.commit()
            session.refresh(sales_order)

            wa_digits = re.sub(r"\D", "", settings.get("storefront_whatsapp") or settings.get("contact_phone") or "")
            whatsapp_url = None
            if wa_digits:
                wa_msg = (
                    f"Hi! I just placed Order *{order_number}* from your online storefront:\n\n"
                    + "\n".join(f"• {li['name']} × {li['quantity']:g} ({order_currency} {li['line_total']:.2f})" for li in line_summaries)
                    + f"\n\n*Total: {order_currency} {grand_total:,.2f}*\nName: {customer_name}"
                    + (f"\nPhone: {clean_phone}" if clean_phone else "")
                    + (f"\nAddress: {body.delivery_address.strip()}" if body.delivery_address and body.delivery_address.strip() else "")
                )
                whatsapp_url = f"https://wa.me/{wa_digits}?text={urllib.parse.quote(wa_msg)}"

            return {
                "ok": True,
                "order_id": sales_order.id,
                "order_number": order_number,
                "lead_id": lead.id,
                "subtotal": round(subtotal, 2),
                "tax_amount": round(total_tax, 2),
                "grand_total": grand_total,
                "currency": order_currency,
                "items": line_summaries,
                "whatsapp_url": whatsapp_url,
            }
    finally:
        platform_management_write.reset(token_write)


@router.get("/catalog")
def get_store_catalog(session: Session = Depends(get_session)):
    """Public catalog of available packages and published inventory items for storefront."""
    tenant_id = _resolve_storefront_tenant_id(session, None)
    with using_tenant(tenant_id):
        default_currency = tenant_settings.get_setting(tenant_id, "default_currency", "USD") or "USD"
        inv_items = session.exec(select(InventoryItem).order_by(InventoryItem.created_at.desc())).all()
        suppliers = session.exec(select(InventorySupplier)).all()
        supplier_cost_by_item: Dict[int, float] = {}
        for s in suppliers:
            if s.unit_cost and s.unit_cost > 0:
                if s.is_preferred or s.item_id not in supplier_cost_by_item:
                    supplier_cost_by_item[s.item_id] = float(s.unit_cost)

        custom_items = []
        for it in inv_items:
            if (it.status or "Active") != "Active" or "shop:active" not in (it.tags or []):
                continue
            built = _build_storefront_item(it, default_currency, supplier_cost_by_item)
            custom_items.append({
                **built,
                "description": built["description"] or "High-quality verified item available in store.",
                "photo_url": built["photo_url"] or "https://images.unsplash.com/photo-1460925895917-afdab827c52f?auto=format&fit=crop&w=600&q=80",
            })

        return {"items": custom_items if custom_items else DEFAULT_STORE_SERVICES}


@router.post("/items")
def create_shop_item(
    payload: Dict[str, Any],
    session: Session = Depends(get_session)
):
    """Post an inventory item directly to the storefront, verified by security key SERP123."""
    sec_key = payload.get("security_key") or ""
    if sec_key.strip() != "SERP123":
        raise HTTPException(
            status_code=403,
            detail="Invalid security key. Key must be SERP123 to post inventory items on the shop."
        )

    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Item name is required.")

    code = (payload.get("code") or f"SKU-{uuid.uuid4().hex[:6].upper()}").strip()
    category = (payload.get("category") or "General Inventory").strip()
    description = (payload.get("description") or "").strip()
    photo_url = payload.get("photo_url") or None
    unit = (payload.get("unit") or "pcs").strip()
    unit_price = float(payload.get("unit_price") or 100.0)
    badge = (payload.get("badge") or "New Arrival").strip()
    current_stock = float(payload.get("current_stock") or 10.0)
    min_stock = float(payload.get("min_stock") or 0.0)

    tags = list(payload.get("tags") or [])
    tags.append("shop:active")
    tags.append(f"price:{unit_price}")
    tags.append(f"badge:{badge}")

    tenant_id = current_tenant_id.get()
    if tenant_id is None or tenant_id < 1:
        first_t = session.exec(select(Tenant)).first()
        tenant_id = first_t.id if first_t else 1
        current_tenant_id.set(tenant_id)
    platform_management_write.set(True)

    item = InventoryItem(
        code=code,
        name=name,
        category=category,
        description=description,
        photo_url=photo_url,
        unit=unit,
        current_stock=current_stock,
        min_stock=min_stock,
        tags=tags,
        tenant_id=tenant_id
    )
    session.add(item)
    session.commit()
    session.refresh(item)

    # Also add default supplier record with unit_price
    supplier = InventorySupplier(
        item_id=item.id,
        supplier_name="SerpHawk Direct",
        unit_cost=unit_price,
        currency="USD",
        is_preferred=True,
        tenant_id=tenant_id
    )
    session.add(supplier)
    session.commit()

    return {"success": True, "item": item}


@router.post("/proposals")
def create_customer_proposal(payload: Dict[str, Any], session: Session = Depends(get_session)):
    """
    Creates a new proposal and lead directly from the customer storefront cart.
    Returns a live discussion URL where customer and sales team can negotiate and accept.
    """
    tenant_id = current_tenant_id.get()
    if tenant_id is None or tenant_id < 1:
        first_t = session.exec(select(Tenant)).first()
        tenant_id = first_t.id if first_t else 1
        current_tenant_id.set(tenant_id)
    platform_management_write.set(True)

    company_name = (payload.get("company_name") or "Prospective Client").strip()
    contact_name = (payload.get("contact_name") or company_name).strip()
    email = (payload.get("email") or "").strip().lower()
    phone = (payload.get("phone") or "").strip()
    notes = (payload.get("notes") or "").strip()
    items = payload.get("items") or []

    if not items:
        raise HTTPException(status_code=400, detail="Cart is empty. Please select at least one item.")
    if not email and not phone:
        raise HTTPException(status_code=400, detail="Please provide either an email or phone number to receive your proposal.")

    # Calculate total
    total_val = 0.0
    formatted_line_items = []
    for it in items:
        qty = max(1, int(it.get("quantity") or 1))
        price = float(it.get("unit_price") or it.get("price") or 0.0)
        item_total = qty * price
        total_val += item_total
        formatted_line_items.append({
            "id": it.get("id"),
            "name": it.get("name"),
            "category": it.get("category"),
            "unit_price": price,
            "quantity": qty,
            "total": item_total
        })

    # 1. Create or Find Lead in CRM
    lead = None
    if email:
        lead_q = select(Lead).where(Lead.email == email)
        if tenant_id:
            lead_q = lead_q.where(Lead.tenant_id == tenant_id)
        lead = session.exec(lead_q).first()

    if not lead:
        lead = Lead(
            tenant_id=tenant_id,
            company_name=company_name,
            email=email or None,
            phone=phone or None,
            source="Storefront / Shop",
            status="Proposal Sent",
            deal_value=total_val,
            notes=f"Created via Storefront Cart.\nCustomer Note: {notes}\nItems: {', '.join(it['name'] for it in formatted_line_items)}",
            custom_fields={
                "channel": "Storefront",
                "cart_total": total_val,
                "initial_contact": contact_name
            }
        )
        session.add(lead)
        session.flush()

        # Add Contact
        if contact_name:
            c_parts = contact_name.strip().split(" ", 1)
            c_fname = c_parts[0]
            c_lname = c_parts[1] if len(c_parts) > 1 else ""
            c = Contact(
                tenant_id=tenant_id,
                lead_id=lead.id,
                first_name=c_fname,
                last_name=c_lname,
                full_name=contact_name,
                email=email or None,
                mobile_number=phone or None,
                designation="Prospect / Buyer",
                department="Purchasing"
            )
            session.add(c)
    else:
        # Update existing lead status and deal value
        lead.deal_value = (lead.deal_value or 0.0) + total_val
        lead.notes = (lead.notes or "") + f"\n\n[Storefront Cart Update]: Added {len(formatted_line_items)} items ($ {total_val:.2f})."
        session.add(lead)
        session.flush()

    # 2. Create Proposal in CRM
    share_token = str(uuid.uuid4())
    initial_discussion = [
        {
            "id": str(uuid.uuid4()),
            "sender": contact_name,
            "role": "Customer",
            "message": f"Hello, I generated this proposal from your storefront with {len(formatted_line_items)} items. Looking forward to discussing implementation details!",
            "timestamp": _utcnow().isoformat()
        }
    ]
    if notes:
        initial_discussion.append({
            "id": str(uuid.uuid4()),
            "sender": contact_name,
            "role": "Customer",
            "message": f"Special requirements / Note: {notes}",
            "timestamp": _utcnow().isoformat()
        })

    proposal = Proposal(
        tenant_id=tenant_id,
        title=f"Store Proposal for {company_name}",
        lead_id=lead.id,
        recipient_type="lead",
        status="Sent",
        total_value=total_val,
        currency="USD",
        line_items=formatted_line_items,
        notes=f"Customer self-service from Storefront Cart.\nShare Token: {share_token}",
        created_at=_utcnow(),
        updated_at=_utcnow()
    )
    session.add(proposal)
    session.flush()

    # Log activity in CRM
    activity = ActivityLog(
        action="Proposal Created",
        method="STOREFRONT_CART",
        content=f"Customer {contact_name} ({company_name}) built a proposal cart worth ${total_val:,.2f} via Storefront.",
        leadId=lead.id,
        createdAt=_utcnow()
    )
    session.add(activity)

    session.commit()

    return {
        "ok": True,
        "proposal_id": proposal.id,
        "share_token": share_token,
        "lead_id": lead.id,
        "total_value": total_val,
        "share_url": f"/proposals/{proposal.id}?token={share_token}",
        "message": "Proposal successfully generated and logged in CRM."
    }


@router.get("/proposals/{proposal_id}")
def get_public_proposal(proposal_id: int, token: Optional[str] = None, session: Session = Depends(get_session)):
    """Fetch proposal details for public view & discussion."""
    proposal = session.get(Proposal, proposal_id)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found.")

    lead_name = "Valued Customer"
    if proposal.lead_id:
        l = session.get(Lead, proposal.lead_id)
        if l:
            lead_name = l.company_name

    return {
        "ok": True,
        "proposal": {
            "id": proposal.id,
            "title": proposal.title,
            "status": proposal.status,
            "total_value": proposal.total_value,
            "currency": getattr(proposal, "currency", "USD") or "USD",
            "line_items": proposal.line_items or [],
            "notes": proposal.notes,
            "created_at": proposal.created_at.isoformat() if proposal.created_at else None,
            "signed_at": proposal.signed_at.isoformat() if proposal.signed_at else None,
            "client_name": lead_name
        }
    }


@router.post("/proposals/{proposal_id}/discussion")
def add_proposal_discussion(proposal_id: int, payload: Dict[str, Any], session: Session = Depends(get_session)):
    """Append a message to the proposal negotiation / discussion thread."""
    proposal = session.get(Proposal, proposal_id)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found.")

    sender = payload.get("sender") or "Client"
    message = (payload.get("message") or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    # Record message in CRM activity log
    act = ActivityLog(
        action="Proposal Discussion",
        method="STOREFRONT_NEGOTIATION",
        content=f"[{sender} on Proposal #{proposal_id}]: {message}",
        leadId=proposal.lead_id or 0,
        createdAt=_utcnow()
    )
    session.add(act)
    session.commit()

    return {
        "ok": True,
        "message_entry": {
            "id": str(uuid.uuid4()),
            "sender": sender,
            "message": message,
            "timestamp": _utcnow().isoformat()
        }
    }
