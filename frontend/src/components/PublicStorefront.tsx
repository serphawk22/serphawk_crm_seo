"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ShoppingBag,
  Search,
  Plus,
  Minus,
  Trash2,
  X,
  Check,
  Copy,
  Share2,
  ExternalLink,
  MessageCircle,
  Package,
  AlertTriangle,
  Loader2,
  RefreshCw,
  CheckCircle2,
  Sparkles,
  Globe,
  MapPin,
} from "lucide-react";
import { API_BASE_URL } from "@/config";

export interface StorefrontVariant {
  sku: string;
  name: string;
  selling_price?: number;
  stock?: number;
}

export interface StorefrontProduct {
  id: number;
  code: string;
  name: string;
  brand?: string | null;
  barcode?: string | null;
  category: string;
  unit_price: number;
  tax_rate: number;
  currency: string;
  unit: string;
  current_stock: number;
  min_stock: number;
  in_stock: boolean;
  stock_status: "In Stock" | "Low Stock" | "Out of Stock" | string;
  description: string;
  photo_url?: string | null;
  badge?: string | null;
  variants?: StorefrontVariant[];
  tags?: string[];
  updated_at?: string | null;
}

export interface StorefrontMeta {
  tenant_id: number;
  slug: string;
  title: string;
  tagline: string;
  brand_name: string;
  logo_url?: string | null;
  primary_color: string;
  whatsapp_number: string;
  instagram?: string | null;
  website_url?: string | null;
  support_email?: string | null;
  address?: string | null;
  currency: string;
  show_out_of_stock: boolean;
}

interface CartLine {
  key: string;
  product: StorefrontProduct;
  quantity: number;
  variant?: StorefrontVariant | null;
  unitPrice: number;
}

interface OrderConfirmation {
  order_id: number;
  order_number: string;
  subtotal: number;
  tax_amount: number;
  grand_total: number;
  currency: string;
  items: {
    id: number;
    code: string;
    name: string;
    unit: string;
    quantity: number;
    unit_price: number;
    line_total: number;
  }[];
  whatsapp_url?: string | null;
}

function formatMoney(amount: number, currency = "USD") {
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency: currency || "USD",
      maximumFractionDigits: 2,
    }).format(Number(amount || 0));
  } catch {
    return `${currency} ${Number(amount || 0).toFixed(2)}`;
  }
}

function resolveImgUrl(url?: string | null) {
  if (!url) return null;
  if (url.startsWith("/static")) return `${API_BASE_URL}${url}`;
  return url;
}

function normalizeInstagramUrl(raw?: string | null) {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) return trimmed;
  const handle = trimmed.replace(/^@/, "");
  return `https://instagram.com/${handle}`;
}

export default function PublicStorefront({ storeSlug }: { storeSlug?: string }) {
  const [store, setStore] = useState<StorefrontMeta | null>(null);
  const [items, setItems] = useState<StorefrontProduct[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [syncedAt, setSyncedAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("All");
  const [sortBy, setSortBy] = useState<"featured" | "in_stock" | "price_asc" | "price_desc">("featured");
  const [selectedVariants, setSelectedVariants] = useState<Record<number, string>>({});

  const [cart, setCart] = useState<CartLine[]>([]);
  const [cartOpen, setCartOpen] = useState(false);
  const [copiedShare, setCopiedShare] = useState(false);
  const [toast, setToast] = useState<{ msg: string; type: "ok" | "err" } | null>(null);

  // Checkout fields
  const [customerName, setCustomerName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [checkoutError, setCheckoutError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<OrderConfirmation | null>(null);

  const notify = (msg: string, type: "ok" | "err" = "ok") => {
    setToast({ msg, type });
    setTimeout(() => setToast(null), 3200);
  };

  const fetchStorefront = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      else setRefreshing(true);
      try {
        const qs = storeSlug ? `?store=${encodeURIComponent(storeSlug)}` : "";
        const res = await fetch(`${API_BASE_URL}/shop/storefront${qs}`, { cache: "no-store" });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.detail || "Storefront unavailable");
        }
        const data = await res.json();
        setStore(data.store);
        const fetchedItems: StorefrontProduct[] = data.items || [];
        setItems(fetchedItems);
        setCategories(data.categories || []);
        setSyncedAt(data.synced_at || new Date().toISOString());
        setLoadError(null);

        // Keep cart quantities synced & capped to live stock automatically
        setCart((prev) =>
          prev
            .map((line) => {
              const fresh = fetchedItems.find((i) => i.id === line.product.id);
              if (!fresh || fresh.current_stock <= 0) return null;
              const cappedQty = Math.min(line.quantity, fresh.current_stock);
              return {
                ...line,
                product: fresh,
                quantity: cappedQty,
              };
            })
            .filter((x): x is CartLine => Boolean(x && x.quantity > 0))
        );
      } catch (e: any) {
        if (!silent) setLoadError(e?.message || "Could not load storefront");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [storeSlug]
  );

  useEffect(() => {
    fetchStorefront(false);
    const interval = setInterval(() => fetchStorefront(true), 20000);
    const onFocus = () => fetchStorefront(true);
    window.addEventListener("focus", onFocus);
    return () => {
      clearInterval(interval);
      window.removeEventListener("focus", onFocus);
    };
  }, [fetchStorefront]);

  const accentColor = store?.primary_color || "#2563eb";
  const storeCurrency = store?.currency || "USD";
  const whatsappDigits = (store?.whatsapp_number || "").replace(/\D/g, "");
  const instagramUrl = normalizeInstagramUrl(store?.instagram);

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = items.filter((item) => {
      const matchCat = selectedCategory === "All" || item.category === selectedCategory;
      const matchQuery =
        !q ||
        item.name.toLowerCase().includes(q) ||
        item.code.toLowerCase().includes(q) ||
        (item.brand || "").toLowerCase().includes(q) ||
        (item.category || "").toLowerCase().includes(q) ||
        (item.description || "").toLowerCase().includes(q);
      return matchCat && matchQuery;
    });

    const sorted = [...list];
    if (sortBy === "in_stock") {
      sorted.sort((a, b) => Number(b.in_stock) - Number(a.in_stock) || b.current_stock - a.current_stock);
    } else if (sortBy === "price_asc") {
      sorted.sort((a, b) => a.unit_price - b.unit_price);
    } else if (sortBy === "price_desc") {
      sorted.sort((a, b) => b.unit_price - a.unit_price);
    }
    return sorted;
  }, [items, search, selectedCategory, sortBy]);

  const getItemCartQty = (productId: number) =>
    cart.filter((l) => l.product.id === productId).reduce((sum, l) => sum + l.quantity, 0);

  const addToCart = (product: StorefrontProduct) => {
    if (!product.in_stock || product.current_stock <= 0) {
      notify("This item is currently out of stock", "err");
      return;
    }
    const chosenVarSku = selectedVariants[product.id];
    const variant =
      product.variants && product.variants.length > 0
        ? product.variants.find((v) => v.sku === chosenVarSku) || product.variants[0]
        : null;

    const totalForProduct = getItemCartQty(product.id);
    if (totalForProduct + 1 > product.current_stock) {
      notify(`Only ${product.current_stock} ${product.unit} available in stock`, "err");
      return;
    }

    const lineKey = variant ? `${product.id}:${variant.sku}` : String(product.id);
    const unitPrice =
      variant && variant.selling_price && variant.selling_price > 0
        ? variant.selling_price
        : product.unit_price;

    setCart((prev) => {
      const existing = prev.find((l) => l.key === lineKey);
      if (existing) {
        return prev.map((l) => (l.key === lineKey ? { ...l, quantity: l.quantity + 1 } : l));
      }
      return [...prev, { key: lineKey, product, quantity: 1, variant, unitPrice }];
    });
    notify(`Added "${product.name}" to cart`);
  };

  const changeLineQty = (key: string, delta: number) => {
    setCart((prev) => {
      const target = prev.find((l) => l.key === key);
      if (!target) return prev;
      if (delta > 0) {
        const totalForProduct = prev
          .filter((l) => l.product.id === target.product.id)
          .reduce((s, l) => s + l.quantity, 0);
        if (totalForProduct + delta > target.product.current_stock) {
          notify(`Max available stock is ${target.product.current_stock} ${target.product.unit}`, "err");
          return prev;
        }
      }
      return prev
        .map((l) => (l.key === key ? { ...l, quantity: l.quantity + delta } : l))
        .filter((l) => l.quantity > 0);
    });
  };

  const cartCount = cart.reduce((s, l) => s + l.quantity, 0);
  const cartSubtotal = cart.reduce((s, l) => s + l.unitPrice * l.quantity, 0);
  const cartTax = cart.reduce(
    (s, l) => s + l.unitPrice * l.quantity * ((l.product.tax_rate || 0) / 100),
    0
  );
  const cartGrandTotal = cartSubtotal + cartTax;

  const handleShareStore = async () => {
    const shareUrl = typeof window !== "undefined" ? window.location.href : "";
    if (!shareUrl) return;
    if (typeof navigator !== "undefined" && navigator.share) {
      try {
        await navigator.share({
          title: store?.title || "Online Storefront",
          text: store?.tagline || "Browse our live product catalog & order online",
          url: shareUrl,
        });
        return;
      } catch {
        // user dismissed or unsupported; fall back to clipboard
      }
    }
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopiedShare(true);
      setTimeout(() => setCopiedShare(false), 2200);
      notify("Storefront link copied to clipboard!");
    } catch {}
  };

  const buildWhatsAppCartLink = () => {
    const lines = cart.map(
      (l) =>
        `• ${l.product.name}${l.variant ? ` (${l.variant.name})` : ""} [${l.product.code}] × ${l.quantity} ${l.product.unit} = ${formatMoney(
          l.unitPrice * l.quantity,
          l.product.currency || storeCurrency
        )}`
    );
    const header = `Hello *${store?.title || "Store"}*! I would like to order from your online catalog:`;
    const customerBlock = [
      customerName.trim() ? `Name: ${customerName.trim()}` : "",
      phone.trim() ? `Phone: ${phone.trim()}` : "",
      deliveryAddress.trim() ? `Address: ${deliveryAddress.trim()}` : "",
      notes.trim() ? `Notes: ${notes.trim()}` : "",
    ]
      .filter(Boolean)
      .join("\n");

    const msg = [
      header,
      "",
      ...lines,
      "",
      `*Total: ${formatMoney(cartGrandTotal, storeCurrency)}*`,
      customerBlock ? `\n${customerBlock}` : "",
    ]
      .filter(Boolean)
      .join("\n");

    const base = whatsappDigits ? `https://wa.me/${whatsappDigits}` : "https://wa.me/";
    return `${base}?text=${encodeURIComponent(msg)}`;
  };

  const handleWhatsAppProductInquiry = (product: StorefrontProduct) => {
    const pageUrl = typeof window !== "undefined" ? window.location.href : "";
    const msg = `Hi *${store?.title || "Team"}*! I'm interested in *${product.name}* (${product.code}) priced at ${formatMoney(
      product.unit_price,
      product.currency || storeCurrency
    )}.${pageUrl ? `\nStore link: ${pageUrl}` : ""}`;
    const base = whatsappDigits ? `https://wa.me/${whatsappDigits}` : "https://wa.me/";
    window.open(`${base}?text=${encodeURIComponent(msg)}`, "_blank", "noopener,noreferrer");
  };

  const handleCheckoutSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (cart.length === 0) return;
    if (!customerName.trim()) {
      setCheckoutError("Please enter your name.");
      return;
    }
    if (!phone.trim() && !email.trim()) {
      setCheckoutError("Please enter your phone/WhatsApp number or email address.");
      return;
    }

    setSubmitting(true);
    setCheckoutError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/shop/checkout`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          store: storeSlug || store?.slug || undefined,
          customer_name: customerName.trim(),
          phone: phone.trim() || undefined,
          email: email.trim() || undefined,
          company_name: companyName.trim() || undefined,
          delivery_address: deliveryAddress.trim() || undefined,
          notes: notes.trim() || undefined,
          idempotency_key: `sf-chk-${Date.now()}`,
          items: cart.map((l) => ({
            id: l.product.id,
            quantity: l.quantity,
            variant_sku: l.variant?.sku || undefined,
            variant_name: l.variant?.name || undefined,
          })),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Unable to complete order. Please check item stock and try again.");
      }
      setConfirmation(data);
      setCart([]);
      setCartOpen(false);
      await fetchStorefront(true);
    } catch (err: any) {
      setCheckoutError(err?.message || "Order could not be placed.");
      fetchStorefront(true);
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-zinc-950 flex flex-col items-center justify-center p-6">
        <Loader2 className="w-8 h-8 animate-spin text-blue-600 mb-3" />
        <p className="text-sm font-medium text-slate-600 dark:text-zinc-400">Loading live product catalog…</p>
      </div>
    );
  }

  if (loadError || !store) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-zinc-950 flex items-center justify-center p-6">
        <div className="max-w-md w-full bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 rounded-3xl p-8 text-center shadow-lg space-y-3">
          <div className="w-12 h-12 rounded-2xl bg-amber-50 dark:bg-amber-950/50 text-amber-600 flex items-center justify-center mx-auto">
            <AlertTriangle className="w-6 h-6" />
          </div>
          <h1 className="text-lg font-bold text-slate-900 dark:text-white">Storefront Unavailable</h1>
          <p className="text-sm text-slate-500 dark:text-zinc-400">{loadError || "This online catalog could not be found."}</p>
        </div>
      </div>
    );
  }

  const logoSrc = resolveImgUrl(store.logo_url);

  return (
    <div
      className="min-h-screen bg-slate-50 dark:bg-zinc-950 text-slate-900 dark:text-zinc-100 flex flex-col"
      style={{ ["--store-accent" as any]: accentColor }}
    >
      {/* Toast */}
      {toast && (
        <div
          className={`fixed top-4 right-4 z-[200] px-4 py-3 rounded-2xl shadow-xl text-xs font-bold flex items-center gap-2 ${
            toast.type === "ok" ? "bg-emerald-600 text-white" : "bg-red-600 text-white"
          }`}
        >
          {toast.type === "ok" ? <Check className="w-4 h-4" /> : <AlertTriangle className="w-4 h-4" />}
          <span>{toast.msg}</span>
        </div>
      )}

      {/* Sticky Branded Header */}
      <header className="sticky top-0 z-40 bg-white/90 dark:bg-zinc-950/90 backdrop-blur-md border-b border-slate-200/80 dark:border-zinc-800">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            {logoSrc ? (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img src={logoSrc} alt={store.title} className="h-10 w-10 rounded-xl object-contain bg-white border border-slate-200 p-1 shrink-0" />
            ) : (
              <div
                className="w-10 h-10 rounded-xl text-white font-black text-base flex items-center justify-center shrink-0 shadow-sm"
                style={{ backgroundColor: accentColor }}
              >
                {store.title.charAt(0).toUpperCase()}
              </div>
            )}
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="font-black text-base sm:text-lg tracking-tight truncate">{store.title}</h1>
                <span className="hidden sm:inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200/70 dark:border-emerald-800">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                  Live Stock
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-zinc-400 truncate">{store.tagline}</p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {instagramUrl && (
              <a
                href={instagramUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="hidden sm:inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 text-xs font-semibold hover:border-pink-500 hover:text-pink-600 transition"
              >
                <Sparkles className="w-3.5 h-3.5 text-pink-500" />
                <span>Instagram</span>
              </a>
            )}
            {store.website_url && (
              <a
                href={store.website_url}
                target="_blank"
                rel="noopener noreferrer"
                className="hidden md:inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 text-xs font-semibold hover:border-slate-400 transition"
              >
                <Globe className="w-3.5 h-3.5" />
                <span>Website</span>
              </a>
            )}
            <button
              type="button"
              onClick={handleShareStore}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-zinc-800 transition cursor-pointer"
              title="Share storefront link"
            >
              {copiedShare ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Share2 className="w-3.5 h-3.5" />}
              <span className="hidden sm:inline">{copiedShare ? "Copied" : "Share"}</span>
            </button>

            <button
              type="button"
              onClick={() => setCartOpen(true)}
              className="relative inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-white text-xs font-bold shadow-sm hover:opacity-95 transition cursor-pointer"
              style={{ backgroundColor: accentColor }}
            >
              <ShoppingBag className="w-4 h-4" />
              <span>Cart</span>
              {cartCount > 0 && (
                <span className="px-1.5 py-0.5 rounded-full bg-white/20 text-[11px] font-black">
                  {cartCount}
                </span>
              )}
            </button>
          </div>
        </div>
      </header>

      {/* Order Confirmation Modal */}
      {confirmation && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 rounded-3xl max-w-lg w-full p-6 sm:p-8 shadow-2xl space-y-5">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-2xl bg-emerald-100 dark:bg-emerald-950 text-emerald-600 flex items-center justify-center shrink-0">
                  <CheckCircle2 className="w-7 h-7" />
                </div>
                <div>
                  <p className="text-xs font-bold uppercase tracking-wider text-emerald-600">Order Confirmed</p>
                  <h2 className="text-xl font-black text-slate-900 dark:text-white">{confirmation.order_number}</h2>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setConfirmation(null)}
                className="p-1.5 rounded-xl hover:bg-slate-100 dark:hover:bg-zinc-800 text-slate-400"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <p className="text-xs text-slate-600 dark:text-zinc-400 leading-relaxed">
              Thank you! Your order has been logged and stock has been reserved for your items.
            </p>

            <div className="rounded-2xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 p-4 space-y-2 max-h-52 overflow-y-auto">
              {confirmation.items.map((li) => (
                <div key={`${li.id}-${li.name}`} className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-700 dark:text-zinc-200">
                    {li.name} × {li.quantity} {li.unit}
                  </span>
                  <span className="font-bold">{formatMoney(li.line_total, confirmation.currency)}</span>
                </div>
              ))}
              <div className="pt-2 border-t border-slate-200 dark:border-zinc-800 flex items-center justify-between text-sm font-black">
                <span>Total</span>
                <span>{formatMoney(confirmation.grand_total, confirmation.currency)}</span>
              </div>
            </div>

            <div className="flex flex-col sm:flex-row gap-2.5">
              {confirmation.whatsapp_url && (
                <a
                  href={confirmation.whatsapp_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex-1 py-3 px-4 rounded-xl bg-[#25D366] hover:bg-[#20bd5a] text-white text-xs font-bold flex items-center justify-center gap-2 shadow-sm"
                >
                  <MessageCircle className="w-4 h-4" />
                  <span>Send Order on WhatsApp</span>
                </a>
              )}
              <button
                type="button"
                onClick={() => setConfirmation(null)}
                className="flex-1 py-3 px-4 rounded-xl bg-slate-900 dark:bg-white text-white dark:text-zinc-900 text-xs font-bold cursor-pointer"
              >
                Continue Shopping
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Search, Filters & Sync Bar */}
      <section className="max-w-7xl w-full mx-auto px-4 sm:px-6 pt-6 pb-4 space-y-4">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
          <div className="relative flex-1 max-w-xl">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search products, brand, SKU, category…"
              className="w-full pl-10 pr-4 py-2.5 rounded-2xl bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500/30"
            />
          </div>

          <div className="flex items-center justify-between sm:justify-end gap-2">
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              className="px-3.5 py-2.5 rounded-2xl bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 text-xs font-semibold"
            >
              <option value="featured">Sort: Featured</option>
              <option value="in_stock">Availability: In Stock First</option>
              <option value="price_asc">Price: Low to High</option>
              <option value="price_desc">Price: High to Low</option>
            </select>

            <button
              type="button"
              onClick={() => fetchStorefront(true)}
              className="inline-flex items-center gap-1.5 px-3 py-2.5 rounded-2xl bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 text-xs font-semibold text-slate-600 dark:text-zinc-300 hover:bg-slate-100 cursor-pointer"
              title="Sync latest stock"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin text-blue-600" : ""}`} />
              <span className="hidden md:inline">Sync Stock</span>
            </button>
          </div>
        </div>

        {categories.length > 0 && (
          <div className="flex items-center gap-2 overflow-x-auto pb-1">
            {["All", ...categories].map((cat) => {
              const active = selectedCategory === cat;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setSelectedCategory(cat)}
                  className={`px-3.5 py-1.5 rounded-full text-xs font-bold whitespace-nowrap transition cursor-pointer ${
                    active
                      ? "text-white shadow-sm"
                      : "bg-white dark:bg-zinc-900 text-slate-600 dark:text-zinc-300 border border-slate-200 dark:border-zinc-800 hover:bg-slate-100"
                  }`}
                  style={active ? { backgroundColor: accentColor } : undefined}
                >
                  {cat}
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Product Grid */}
      <main className="max-w-7xl w-full mx-auto px-4 sm:px-6 pb-24 flex-1">
        {filteredItems.length === 0 ? (
          <div className="bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 rounded-3xl p-12 text-center my-6">
            <Package className="w-10 h-10 text-slate-300 dark:text-zinc-700 mx-auto mb-3" />
            <h2 className="text-base font-bold text-slate-800 dark:text-zinc-200">
              {items.length === 0 ? "No products published yet" : "No matching products"}
            </h2>
            <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1">
              {items.length === 0
                ? "Products marked 'Publish to Storefront' in Inventory appear here automatically with live stock."
                : "Try clearing your search or selecting another category."}
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5">
            {filteredItems.map((item) => {
              const imgUrl = resolveImgUrl(item.photo_url);
              const inCartQty = getItemCartQty(item.id);
              const selectedVarSku = selectedVariants[item.id] || item.variants?.[0]?.sku || "";
              const activeVariant = item.variants?.find((v) => v.sku === selectedVarSku);
              const displayPrice =
                activeVariant && activeVariant.selling_price && activeVariant.selling_price > 0
                  ? activeVariant.selling_price
                  : item.unit_price;

              const stockPill = !item.in_stock
                ? {
                    text: "Out of Stock",
                    cls: "bg-red-50 text-red-600 border-red-200 dark:bg-red-950/50 dark:text-red-400 dark:border-red-900",
                  }
                : item.stock_status === "Low Stock"
                ? {
                    text: `Only ${item.current_stock} ${item.unit} left`,
                    cls: "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-900",
                  }
                : {
                    text: `In Stock · ${item.current_stock} ${item.unit}`,
                    cls: "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-900",
                  };

              return (
                <article
                  key={item.id}
                  className={`group bg-white dark:bg-zinc-900 rounded-3xl border border-slate-200/90 dark:border-zinc-800 overflow-hidden flex flex-col shadow-xs hover:shadow-xl transition-all duration-200 ${
                    !item.in_stock ? "opacity-80" : ""
                  }`}
                >
                  <div className="relative aspect-[4/3] bg-slate-100 dark:bg-zinc-800 overflow-hidden">
                    {imgUrl ? (
                      /* eslint-disable-next-line @next/next/no-img-element */
                      <img
                        src={imgUrl}
                        alt={item.name}
                        className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                      />
                    ) : (
                      <div className="w-full h-full flex flex-col items-center justify-center text-slate-300 dark:text-zinc-600">
                        <Package className="w-12 h-12" />
                      </div>
                    )}

                    {item.badge && (
                      <span
                        className={`absolute top-3 left-3 px-2.5 py-1 rounded-full text-[10px] font-black uppercase tracking-wider shadow-xs ${
                          !item.in_stock
                            ? "bg-red-600 text-white"
                            : "bg-white/95 dark:bg-zinc-900/95 text-slate-900 dark:text-white"
                        }`}
                      >
                        {item.badge}
                      </span>
                    )}

                    <button
                      type="button"
                      onClick={() => handleWhatsAppProductInquiry(item)}
                      title="Ask about this product on WhatsApp"
                      className="absolute top-3 right-3 w-8 h-8 rounded-full bg-white/95 dark:bg-zinc-900/95 text-[#25D366] flex items-center justify-center shadow-sm hover:scale-105 transition cursor-pointer"
                    >
                      <MessageCircle className="w-4 h-4" />
                    </button>
                  </div>

                  <div className="p-4 sm:p-5 flex-1 flex flex-col justify-between space-y-4">
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400 font-medium">
                        <span className="truncate">{item.brand || item.category}</span>
                        <span className="font-mono">{item.code}</span>
                      </div>
                      <h3 className="font-bold text-base text-slate-900 dark:text-white leading-snug line-clamp-2">
                        {item.name}
                      </h3>
                      {item.description && (
                        <p className="text-xs text-slate-500 dark:text-zinc-400 line-clamp-2 leading-relaxed">
                          {item.description}
                        </p>
                      )}

                      {item.variants && item.variants.length > 0 && (
                        <div className="pt-2 flex flex-wrap gap-1.5">
                          {item.variants.map((v) => {
                            const active = selectedVarSku === v.sku;
                            return (
                              <button
                                key={v.sku}
                                type="button"
                                onClick={() => setSelectedVariants((prev) => ({ ...prev, [item.id]: v.sku }))}
                                className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition cursor-pointer ${
                                  active
                                    ? "border-blue-600 bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
                                    : "border-slate-200 dark:border-zinc-700 text-slate-600 dark:text-zinc-300"
                                }`}
                              >
                                {v.name}
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    <div className="space-y-3 pt-2 border-t border-slate-100 dark:border-zinc-800/80">
                      <div className="flex items-baseline justify-between gap-2">
                        <div>
                          <span className="text-lg font-black text-slate-900 dark:text-white">
                            {formatMoney(displayPrice, item.currency || storeCurrency)}
                          </span>
                          <span className="text-[11px] text-slate-400 ml-1">/ {item.unit}</span>
                        </div>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${stockPill.cls}`}>
                          {stockPill.text}
                        </span>
                      </div>

                      <button
                        type="button"
                        disabled={!item.in_stock || inCartQty >= item.current_stock}
                        onClick={() => addToCart(item)}
                        className="w-full py-2.5 px-4 rounded-2xl text-xs font-bold text-white shadow-xs transition flex items-center justify-center gap-1.5 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer hover:opacity-95"
                        style={{ backgroundColor: !item.in_stock ? "#64748b" : accentColor }}
                      >
                        {!item.in_stock ? (
                          <span>Out of Stock</span>
                        ) : inCartQty >= item.current_stock ? (
                          <span>Max Stock in Cart ({inCartQty})</span>
                        ) : (
                          <>
                            <Plus className="w-4 h-4" />
                            <span>{inCartQty > 0 ? `Add More (${inCartQty} in cart)` : "Add to Cart"}</span>
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </main>

      {/* Floating Bottom Cart Bar on Mobile */}
      {cartCount > 0 && !cartOpen && (
        <div className="fixed bottom-4 inset-x-4 sm:left-auto sm:right-6 sm:w-96 z-40">
          <button
            type="button"
            onClick={() => setCartOpen(true)}
            className="w-full py-3.5 px-5 rounded-2xl text-white shadow-2xl flex items-center justify-between text-xs font-bold cursor-pointer"
            style={{ backgroundColor: accentColor }}
          >
            <span className="flex items-center gap-2">
              <ShoppingBag className="w-4 h-4" />
              <span>
                {cartCount} {cartCount === 1 ? "item" : "items"} in cart
              </span>
            </span>
            <span className="font-black text-sm">
              Checkout · {formatMoney(cartGrandTotal, storeCurrency)}
            </span>
          </button>
        </div>
      )}

      {/* Slide-over Cart & Checkout Drawer */}
      {cartOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex justify-end"
          onClick={(e) => {
            if (e.target === e.currentTarget) setCartOpen(false);
          }}
        >
          <div className="w-full max-w-md bg-white dark:bg-zinc-900 h-full flex flex-col shadow-2xl">
            <div className="px-6 py-4 border-b border-slate-200 dark:border-zinc-800 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <ShoppingBag className="w-5 h-5" style={{ color: accentColor }} />
                <div>
                  <h2 className="font-black text-base">Your Order Cart</h2>
                  <p className="text-[11px] text-slate-500">Live stock verified at checkout</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setCartOpen(false)}
                className="p-2 rounded-xl hover:bg-slate-100 dark:hover:bg-zinc-800 text-slate-400 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {cart.length === 0 ? (
              <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
                <ShoppingBag className="w-12 h-12 text-slate-300 dark:text-zinc-700 mb-3" />
                <p className="font-bold text-sm text-slate-700 dark:text-zinc-300">Your cart is empty</p>
                <p className="text-xs text-slate-500 mt-1">Add in-stock products from the catalog to place an order.</p>
              </div>
            ) : (
              <form onSubmit={handleCheckoutSubmit} className="flex-1 overflow-y-auto p-6 space-y-6">
                {/* Line Items */}
                <div className="space-y-3">
                  {cart.map((line) => (
                    <div
                      key={line.key}
                      className="p-3.5 rounded-2xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 flex items-center justify-between gap-3"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="font-bold text-xs text-slate-900 dark:text-white truncate">
                          {line.product.name}
                          {line.variant ? ` (${line.variant.name})` : ""}
                        </p>
                        <p className="text-[11px] text-slate-500">
                          {formatMoney(line.unitPrice, line.product.currency || storeCurrency)} / {line.product.unit} ·{" "}
                          <span className="text-emerald-600 font-semibold">
                            {line.product.current_stock} avail
                          </span>
                        </p>
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => changeLineQty(line.key, -1)}
                          className="w-7 h-7 rounded-lg bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 flex items-center justify-center hover:bg-slate-100 cursor-pointer"
                        >
                          <Minus className="w-3 h-3" />
                        </button>
                        <span className="w-7 text-center text-xs font-black">{line.quantity}</span>
                        <button
                          type="button"
                          onClick={() => changeLineQty(line.key, 1)}
                          className="w-7 h-7 rounded-lg bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 flex items-center justify-center hover:bg-slate-100 cursor-pointer"
                        >
                          <Plus className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setCart((prev) => prev.filter((l) => l.key !== line.key))}
                          className="ml-1 p-1.5 text-slate-400 hover:text-red-500 cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Totals */}
                <div className="p-4 rounded-2xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 space-y-1.5 text-xs">
                  <div className="flex justify-between text-slate-500">
                    <span>Subtotal</span>
                    <span className="font-semibold text-slate-800 dark:text-zinc-200">
                      {formatMoney(cartSubtotal, storeCurrency)}
                    </span>
                  </div>
                  {cartTax > 0 && (
                    <div className="flex justify-between text-slate-500">
                      <span>Estimated Tax</span>
                      <span className="font-semibold text-slate-800 dark:text-zinc-200">
                        {formatMoney(cartTax, storeCurrency)}
                      </span>
                    </div>
                  )}
                  <div className="pt-2 border-t border-slate-200 dark:border-zinc-800 flex justify-between text-sm font-black">
                    <span>Total</span>
                    <span>{formatMoney(cartGrandTotal, storeCurrency)}</span>
                  </div>
                </div>

                {/* Customer Details */}
                <div className="space-y-3">
                  <p className="text-xs font-bold uppercase tracking-wider text-slate-400">Delivery & Contact Details</p>

                  <input
                    type="text"
                    required
                    placeholder="Your Full Name *"
                    value={customerName}
                    onChange={(e) => setCustomerName(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 text-xs"
                  />
                  <div className="grid grid-cols-2 gap-2.5">
                    <input
                      type="tel"
                      placeholder="Phone / WhatsApp *"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 text-xs"
                    />
                    <input
                      type="email"
                      placeholder="Email (optional)"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 text-xs"
                    />
                  </div>
                  <input
                    type="text"
                    placeholder="Company Name (optional)"
                    value={companyName}
                    onChange={(e) => setCompanyName(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 text-xs"
                  />
                  <textarea
                    rows={2}
                    placeholder="Delivery Address"
                    value={deliveryAddress}
                    onChange={(e) => setDeliveryAddress(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 text-xs"
                  />
                  <input
                    type="text"
                    placeholder="Order notes / special instructions"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 text-xs"
                  />
                </div>

                {checkoutError && (
                  <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-800 text-xs text-red-600 dark:text-red-400 flex items-start gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{checkoutError}</span>
                  </div>
                )}

                <div className="space-y-2.5 pt-2">
                  <button
                    type="submit"
                    disabled={submitting}
                    className="w-full py-3.5 px-4 rounded-2xl text-white text-xs font-black shadow-md hover:opacity-95 disabled:opacity-50 flex items-center justify-center gap-2 cursor-pointer"
                    style={{ backgroundColor: accentColor }}
                  >
                    {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
                    <span>
                      {submitting
                        ? "Placing Order…"
                        : `Place Order Online · ${formatMoney(cartGrandTotal, storeCurrency)}`}
                    </span>
                  </button>

                  <a
                    href={buildWhatsAppCartLink()}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="w-full py-3 px-4 rounded-2xl bg-[#25D366] hover:bg-[#20bd5a] text-white text-xs font-bold flex items-center justify-center gap-2 shadow-xs transition"
                  >
                    <MessageCircle className="w-4 h-4" />
                    <span>Order via WhatsApp</span>
                  </a>
                </div>
              </form>
            )}
          </div>
        </div>
      )}

      {/* Footer */}
      <footer className="border-t border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-950 py-6 px-4 sm:px-6 text-xs text-slate-500 dark:text-zinc-400">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="flex items-center gap-2 flex-wrap justify-center sm:justify-start">
            <span className="font-bold text-slate-700 dark:text-zinc-200">{store.brand_name}</span>
            {store.address && (
              <span className="inline-flex items-center gap-1">
                · <MapPin className="w-3 h-3" /> {store.address}
              </span>
            )}
          </div>
          <div className="flex items-center gap-3">
            {syncedAt && (
              <span className="text-[11px] text-slate-400">
                Live inventory synced {new Date(syncedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
              </span>
            )}
            {whatsappDigits && (
              <a
                href={`https://wa.me/${whatsappDigits}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-[#25D366] font-bold hover:underline"
              >
                <MessageCircle className="w-3.5 h-3.5" /> WhatsApp Us
              </a>
            )}
          </div>
        </div>
      </footer>
    </div>
  );
}
