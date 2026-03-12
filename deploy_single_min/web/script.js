const IS_HTTP_PAGE = window.location.protocol === "http:" || window.location.protocol === "https:";
const IS_LOCAL_HOST = /^(localhost|127\.0\.0\.1)$/i.test(window.location.hostname || "");
const APP_CONFIG = (window.APP_CONFIG && typeof window.APP_CONFIG === "object") ? window.APP_CONFIG : {};

function resolveDefaultDecartBase() {
    const explicit = APP_CONFIG.decartApiBase || window.DECART_API_BASE;
    if (typeof explicit === "string" && explicit.trim()) return explicit.trim();
    if (!IS_HTTP_PAGE) return "http://127.0.0.1:8000";
    if (IS_LOCAL_HOST && window.location.port !== "8000") return "http://127.0.0.1:8000";
    return window.location.origin;
}

function resolveDefaultEventsBase() {
    const explicit = APP_CONFIG.eventsApiBase || APP_CONFIG.telemetryApiBase || window.EVENTS_API_BASE || window.TELEMETRY_API_BASE;
    if (typeof explicit === "string" && explicit.trim()) return explicit.trim();
    if (!IS_HTTP_PAGE) return "";
    if (IS_LOCAL_HOST && window.location.port === "8000") return "http://127.0.0.1:7072";
    return window.location.origin;
}

function pickNumber(value, fallback) {
    const num = Number(value);
    return Number.isFinite(num) ? num : fallback;
}

const STUDIO_CONFIG = {
    decartModel: String(APP_CONFIG.decartModel || "lucy_2_rt").trim() || "lucy_2_rt",
    frameIntervalMs: Math.max(200, pickNumber(APP_CONFIG.frameIntervalMs, 900)),
    frameQuality: Math.min(1, Math.max(0.4, pickNumber(APP_CONFIG.frameQuality, 0.9))),
    productPresetMap: (APP_CONFIG.productPresets && typeof APP_CONFIG.productPresets === "object") ? APP_CONFIG.productPresets : {},
};

const API_BASE = {
    qwen: String(APP_CONFIG.qwenApiBase || window.QWEN_API_BASE || "https://qwen-api.azurewebsites.net").trim(),
    decart: String(resolveDefaultDecartBase()).trim(),
    assistant: String(resolveDefaultDecartBase()).trim(),
    events: String(resolveDefaultEventsBase()).trim(),
    llm: String(APP_CONFIG.llmApiBase || window.LLM_API_BASE || "https://chatbot-api.azurewebsites.net").trim(),
};

const catalogState = { items: [], currentCategory: "all", currentQuery: "" };
const FITMATE_LEGACY_SESSION_STORAGE_KEY = "fitmate_session_id";
const FITMATE_LEGACY_HISTORY_STORAGE_KEY = "fitmate_history_v1";
const FITMATE_LEGACY_CONTEXT_STORAGE_KEY = "fitmate_context_v1";
const FITMATE_SESSION_STORAGE_KEY = "fitmate_shared_session_id";
const FITMATE_HISTORY_STORAGE_KEY = "fitmate_shared_history_v1";
const FITMATE_UI_STORAGE_KEY = "fitmate_ui_state_v1";
const FITMATE_CONTEXT_STORAGE_KEY = "fitmate_shared_context_v1";
const FITMATE_STYLE_STORAGE_KEY = "fitmate_shared_style_v1";
const TELEMETRY_SESSION_STORAGE_KEY = "fs_telemetry_session_id";
const TELEMETRY_ANONYMOUS_STORAGE_KEY = "fs_telemetry_anonymous_id";
const FITMATE_POPUP_WINDOW_NAME = "fitmate_workspace_window";
const FITMATE_POPUP_FEATURES = "popup=yes,width=1280,height=920,left=120,top=80,resizable=yes,scrollbars=yes";
const FITMATE_DEFAULT_WIDTH = 380;
const FITMATE_DEFAULT_HEIGHT = 520;
const FITMATE_EXPANDED_WIDTH = 700;
const FITMATE_EXPANDED_HEIGHT = 560;
const FITMATE_MIN_WIDTH = 320;
const FITMATE_MIN_HEIGHT = 420;
const FITMATE_MAX_WIDTH = 760;
const FITMATE_MAX_HEIGHT = 720;
const FITMATE_MAX_HISTORY_ITEMS = 40;
const FITMATE_DEFAULT_GREETING = "Ask for fit ideas, styling direction, or a product code to try in FitStream.";
const assistantState = {
    sessionId: "",
    loading: false,
    history: [],
    hydrated: false,
    viewportBound: false,
    contextSnapshot: null,
    styleState: null,
    popupWindow: null,
    ui: {
        open: false,
        expanded: false,
        width: FITMATE_DEFAULT_WIDTH,
        height: FITMATE_DEFAULT_HEIGHT,
    },
    resize: {
        active: false,
        startX: 0,
        startY: 0,
        startWidth: FITMATE_DEFAULT_WIDTH,
        startHeight: FITMATE_DEFAULT_HEIGHT,
    },
};
const studioState = {
    stream: null,
    sessionId: null,
    intervalTimer: null,
    frameInFlight: false,
    decartClient: null,
    decartSdk: null,
    decartMode: "off",
    selectedProductPreset: null,
    captureItems: [],
    captureCountdownTimer: null,
    captureCountdownTargetAt: 0,
};
const detailTryOnState = {
    uploadedFile: null,
    segmentationFilename: "",
    step2ResultFile: "",
    selectedBackground: "",
    originalImageDimensions: null,
    finalImageSrc: "",
    finalOutputUrl: "",
};

const DETAIL_QWEN_LIMITS = Object.freeze({
    azimuth: { min: 0, max: 359, step: 1 },
    elevation: { min: -30, max: 60, step: 1 },
});

const detailCameraState = {
    dragMode: "",
    pointerId: null,
    previewImageSrc: "",
    previewImage: null,
    lastCanvasSize: "",
};

const telemetryState = {
    pageViewed: false,
    viewedProductCodes: new Set(),
};

let currentDetailProduct = null;

function $(id) { return document.getElementById(id); }
function isIndexPage() { return !!document.querySelector(".product-grid") && !!document.querySelector("[data-category-link]"); }
function isDetailPage() { return !!$("detailMainImg"); }
function isStudioPage() { return !!$("inputCamera"); }
function isFitMatePage() { return !!document.querySelector("[data-fitmate-page]"); }
function apiUrl(service, path) {
    const base = String(API_BASE[service] || "").trim().replace(/\/$/, "");
    return base ? `${base}${path}` : path;
}

function getTelemetrySessionId() {
    try {
        const existing = sessionStorage.getItem(TELEMETRY_SESSION_STORAGE_KEY);
        if (existing && existing.trim()) return existing.trim();
        const generated = (window.crypto && typeof window.crypto.randomUUID === "function")
            ? window.crypto.randomUUID()
            : `telemetry_${Date.now()}_${Math.random().toString(16).slice(2)}`;
        sessionStorage.setItem(TELEMETRY_SESSION_STORAGE_KEY, generated);
        return generated;
    } catch (_) {
        return `telemetry_${Date.now()}`;
    }
}

function getTelemetryEventSessionId() {
    return getTelemetrySessionId();
}

function getTelemetryAnonymousId() {
    try {
        const existing = localStorage.getItem(TELEMETRY_ANONYMOUS_STORAGE_KEY);
        if (existing && existing.trim()) return existing.trim();
        const generated = (window.crypto && typeof window.crypto.randomUUID === "function")
            ? window.crypto.randomUUID()
            : `anon_${Date.now()}_${Math.random().toString(16).slice(2)}`;
        localStorage.setItem(TELEMETRY_ANONYMOUS_STORAGE_KEY, generated);
        return generated;
    } catch (_) {
        return "";
    }
}

function getCurrentPageName() {
    if (isFitMatePage()) return "fitmate";
    if (isStudioPage()) return "studio";
    if (isDetailPage()) return "detail";
    return "catalog";
}

function getCurrentSelectedProductCode() {
    if (isDetailPage()) return String(currentDetailProduct?.code || "").trim();
    if (isStudioPage()) return String(studioState.selectedProductPreset?.code || "").trim();
    const snapshot = getFitMateContextSnapshot();
    return String(snapshot?.selected_product?.code || "").trim();
}

async function sendTelemetryEvent(eventName, payload = {}, options = {}) {
    const target = apiUrl("events", "/api/events/collect");
    if (!target) return null;
    const body = {
        event_name: String(eventName || "").trim(),
        occurred_at: new Date().toISOString(),
        session_id: String(options.sessionId || getTelemetrySessionId()).trim(),
        anonymous_id: String(options.anonymousId || getTelemetryAnonymousId()).trim(),
        locale: String(options.locale || navigator.language || "ko-KR").trim(),
        language: String(options.language || String(navigator.language || "").split("-")[0] || "unknown").trim().toLowerCase(),
        page: String(options.page || getCurrentPageName()).trim(),
        selected_product_code: String(options.selectedProductCode || getCurrentSelectedProductCode()).trim(),
        payload: payload && typeof payload === "object" ? payload : {},
    };
    if (!body.selected_product_code) delete body.selected_product_code;
    if (!body.anonymous_id) delete body.anonymous_id;
    try {
        const response = await fetch(target, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
            keepalive: true,
        });
        if (!response.ok) return null;
        return await response.json().catch(() => null);
    } catch (_) {
        return null;
    }
}
function normalizeToken(value) { return String(value || "").trim().toLowerCase().replace(/[\s_-]+/g, ""); }
function uniqueStrings(values) {
    const seen = new Set();
    const result = [];
    for (const value of values || []) {
        const text = String(value || "").trim();
        if (!text) continue;
        const key = text.toLowerCase();
        if (seen.has(key)) continue;
        seen.add(key);
        result.push(text);
    }
    return result;
}
function escapeHtml(value) {
    return String(value || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}
function buildProductSummary(item) {
    if (item.summary) return String(item.summary).trim();
    const tags = Array.isArray(item.style_tags) ? item.style_tags.filter(Boolean) : [];
    const gender = String(item.gender || "").trim();
    const parts = [];
    if (tags.length) parts.push(tags.join(", "));
    if (gender) parts.push(gender.toUpperCase());
    return parts.join(" | ");
}
function normalizeCatalogItem(item, index = 0) {
    const code = String(item?.code || item?.id || `item_${index + 1}`).trim();
    const name = String(item?.name || code || `Product ${index + 1}`).trim();
    const category = String(item?.category || "all").trim().toLowerCase() || "all";
    const styleTags = Array.isArray(item?.style_tags) ? item.style_tags.map((tag) => String(tag || "").trim()).filter(Boolean) : [];
    const aliases = uniqueStrings([...(Array.isArray(item?.aliases) ? item.aliases : []), code, code.toUpperCase(), name]);
    const lookImages = Array.isArray(item?.look_images) ? item.look_images.filter(Boolean) : [];
    const productImages = Array.isArray(item?.product_images) ? item.product_images.filter(Boolean) : [];
    const allImages = uniqueStrings([...(Array.isArray(item?.all_images) ? item.all_images : []), ...lookImages, ...productImages]);
    const thumbnailUrl = String(item?.thumbnail_url || lookImages[0] || productImages[0] || allImages[0] || item?.img || "").trim();
    const referenceImageUrl = String(item?.reference_image_url || productImages[0] || lookImages[0] || thumbnailUrl || "").trim();
    const referenceImageFetchUrl = String(item?.reference_image_fetch_url || "").trim() || apiUrl("decart", `/v1/products/${encodeURIComponent(code)}/reference-image`);
    return {
        code,
        id: code,
        name,
        category,
        gender: String(item?.gender || "").trim(),
        style_tags: styleTags,
        summary: buildProductSummary({ ...item, style_tags: styleTags }),
        price: String(item?.price || "").trim(),
        thumbnail_url: thumbnailUrl,
        reference_image_url: referenceImageUrl,
        reference_image_fetch_url: referenceImageFetchUrl,
        all_images: allImages,
        look_images: lookImages,
        product_images: productImages,
        aliases,
        prompt: String(item?.prompt || "").trim(),
    };
}
function normalizePresetFromConfig(code, preset) {
    return normalizeCatalogItem({
        code,
        name: preset?.name || code,
        summary: preset?.summary || "",
        thumbnail_url: preset?.thumbnail_url || preset?.reference_image_url || "",
        reference_image_url: preset?.reference_image_url || preset?.thumbnail_url || "",
        prompt: preset?.prompt || "",
        aliases: Array.isArray(preset?.aliases) ? preset.aliases : [preset?.name || ""],
    });
}
function fallbackCatalogFromConfig() {
    return Object.entries(STUDIO_CONFIG.productPresetMap || {}).map(([code, preset]) => normalizePresetFromConfig(code, preset));
}
function getProductTokens(product) {
    return new Set(uniqueStrings([product.code, product.name, ...(product.aliases || [])]).map(normalizeToken).filter(Boolean));
}
function productMatchesQuery(product, query) {
    const token = normalizeToken(query);
    if (!token) return true;
    for (const candidate of getProductTokens(product)) {
        if (candidate === token || candidate.includes(token) || (token.includes(candidate) && candidate.length >= 4)) return true;
    }
    return false;
}
function filterCatalogItems(items, category, query) {
    return (items || []).filter((item) => (category === "all" || item.category === category) && productMatchesQuery(item, query));
}
function getCatalogCategoryLabel(category) {
    if (category === "upper") return "UPPER";
    if (category === "bottom") return "BOTTOM";
    if (category === "overall") return "OVERALL";
    return "ALL";
}
function findCatalogItem(items, query) {
    const normalized = normalizeToken(query);
    if (!normalized) return null;
    return (items || []).find((item) => productMatchesQuery(item, normalized)) || null;
}
async function fetchCatalogList() {
    const response = await fetch(apiUrl("decart", "/v1/products"), { method: "GET" });
    if (!response.ok) throw new Error(`catalog fetch failed: HTTP ${response.status}`);
    const body = await response.json();
    return (Array.isArray(body?.items) ? body.items : []).map((item, index) => normalizeCatalogItem(item, index));
}
async function fetchProductDetail(query) {
    const response = await fetch(apiUrl("decart", `/v1/products/${encodeURIComponent(String(query || "").trim())}`), { method: "GET" });
    if (!response.ok) throw new Error(`product fetch failed: HTTP ${response.status}`);
    return normalizeCatalogItem(await response.json(), 0);
}
async function loadCatalog() {
    try {
        const items = await fetchCatalogList();
        if (items.length) return items;
    } catch (_) {
        // fallback below
    }
    return fallbackCatalogFromConfig();
}
function renderProductGrid(items) {
    const grid = document.querySelector(".product-grid");
    const empty = $("catalogEmpty");
    if (!grid) return;
    if (!items.length) {
        grid.innerHTML = "";
        if (empty) empty.hidden = false;
        return;
    }
    if (empty) empty.hidden = true;
    grid.innerHTML = items.map((item) => `
        <a href="detail.html?code=${encodeURIComponent(item.code)}" class="product-card">
            <div class="product-image-box"><img src="${item.thumbnail_url}" alt="${escapeHtml(item.name)}"></div>
            <div class="product-info">
                <h3>${escapeHtml(item.name)}</h3>
                <p>${escapeHtml(item.summary || item.price || item.code)}</p>
            </div>
        </a>
    `).join("");
}
function updateCatalogMeta(total, visible) {
    const meta = $("catalogMeta");
    if (!meta) return;
    meta.textContent = `${getCatalogCategoryLabel(catalogState.currentCategory)} | ${visible} visible / ${total} total`;
}
function updateCategoryLinks() {
    document.querySelectorAll("[data-category-link]").forEach((link) => {
        const category = String(link.getAttribute("data-category-link") || "all").toLowerCase();
        link.classList.toggle("is-active", category === catalogState.currentCategory);
    });
}
function renderProducts(category = catalogState.currentCategory, query = catalogState.currentQuery) {
    catalogState.currentCategory = category;
    catalogState.currentQuery = query;
    updateCategoryLinks();
    const filtered = filterCatalogItems(catalogState.items, category, query);
    renderProductGrid(filtered);
    updateCatalogMeta(catalogState.items.length, filtered.length);
    refreshFitMateContextFromCurrentPage();
}
function bindCatalogSidebar() {
    document.querySelectorAll("[data-category-link]").forEach((link) => {
        link.addEventListener("click", (event) => {
            event.preventDefault();
            renderProducts(String(link.getAttribute("data-category-link") || "all").toLowerCase(), catalogState.currentQuery);
        });
    });
}
function bindCatalogSearch() {
    const input = $("catalogSearchInput");
    if (!input) return;
    input.addEventListener("input", () => renderProducts(catalogState.currentCategory, input.value));
}
function renderDetailGallery(product) {
    const container = $("detailImagesContainer");
    if (!container) return;
    const images = Array.isArray(product.all_images) && product.all_images.length
        ? product.all_images
        : [...(product.look_images || []), ...(product.product_images || [])];
    container.innerHTML = images.map((url) => `<img class="detail-gallery-image" src="${url}" alt="${escapeHtml(product.name)}">`).join("");
}
function renderDetailProduct(product) {
    currentDetailProduct = product;
    if (!product) {
        if ($("detailTitle")) $("detailTitle").textContent = "Product not found";
        refreshFitMateContextFromCurrentPage();
        return;
    }
    if ($("detailMainImg")) $("detailMainImg").src = product.thumbnail_url || product.reference_image_url || "";
    if ($("detailTitle")) $("detailTitle").textContent = product.name || "-";
    if ($("detailPrice")) $("detailPrice").textContent = product.summary || product.price || "-";
    if ($("detailCode")) $("detailCode").textContent = `PRODUCT ID: ${product.code}`;
    if ($("productImageUrl")) $("productImageUrl").value = product.reference_image_url || "";
    if (isDetailPage()) resetDetailTryOnState();
    renderDetailGallery(product);
    refreshFitMateContextFromCurrentPage();
    const productCode = String(product.code || "").trim();
    if (productCode && !telemetryState.viewedProductCodes.has(productCode)) {
        telemetryState.viewedProductCodes.add(productCode);
        void sendTelemetryEvent("fs.shop.product_viewed", {
            product_name: String(product.name || "").trim(),
            category: String(product.category || "").trim().toLowerCase(),
        }, { selectedProductCode: productCode, page: "detail" });
    }
}
function getCurrentPageRelativeUrl() {
    const current = window.location.pathname.split("/").pop() || "index.html";
    return `${current}${window.location.search || ""}`;
}
function getFitMateSharedStorage() {
    return window.localStorage;
}
function setFitMateSharedItem(key, value) {
    try {
        getFitMateSharedStorage().setItem(key, value);
    } catch (_) {
        // ignore storage access issues
    }
}
function getFitMateSharedItem(key) {
    try {
        return getFitMateSharedStorage().getItem(key);
    } catch (_) {
        return null;
    }
}
function removeFitMateSharedItem(key) {
    try {
        getFitMateSharedStorage().removeItem(key);
    } catch (_) {
        // ignore storage access issues
    }
}
function migrateLegacyFitMateSharedState() {
    try {
        const legacySession = sessionStorage.getItem(FITMATE_LEGACY_SESSION_STORAGE_KEY);
        const legacyHistory = sessionStorage.getItem(FITMATE_LEGACY_HISTORY_STORAGE_KEY);
        const legacyContext = sessionStorage.getItem(FITMATE_LEGACY_CONTEXT_STORAGE_KEY);

        if (!getFitMateSharedItem(FITMATE_SESSION_STORAGE_KEY) && legacySession) {
            setFitMateSharedItem(FITMATE_SESSION_STORAGE_KEY, legacySession);
        }
        if (!getFitMateSharedItem(FITMATE_HISTORY_STORAGE_KEY) && legacyHistory) {
            setFitMateSharedItem(FITMATE_HISTORY_STORAGE_KEY, legacyHistory);
        }
        if (!getFitMateSharedItem(FITMATE_CONTEXT_STORAGE_KEY) && legacyContext) {
            setFitMateSharedItem(FITMATE_CONTEXT_STORAGE_KEY, legacyContext);
        }
    } catch (_) {
        // ignore storage access issues
    }
}
function getFitMateSourceLabel(page) {
    if (page === "detail") return "Product Detail";
    if (page === "studio") return "FitStream Studio";
    if (page === "catalog") return "Catalog";
    if (page === "fitmate") return "FitMate Workspace";
    return "Fitting Space";
}
function buildFitMateProductSnapshot(product) {
    if (!product) return null;
    return {
        code: String(product.code || "").trim(),
        name: String(product.name || "").trim(),
        category: String(product.category || "").trim().toLowerCase(),
        summary: String(product.summary || product.price || "").trim(),
        thumbnail_url: String(product.thumbnail_url || "").trim(),
        reference_image_url: String(product.reference_image_url || "").trim(),
    };
}
function buildFitMateStudioSnapshot() {
    return {
        body_shape: String($("bodyTop1")?.textContent || "").trim(),
        face_shape: String($("faceTop1")?.textContent || "").trim(),
        emotion: String($("emotionTop1")?.textContent || "").trim(),
        manual_prompt: String($("rtPrompt")?.value || "").trim(),
        latest_capture_url: String(studioState.captureItems?.[0]?.image_url || "").trim(),
    };
}
function buildFitMateReusableImagesSnapshot(page, product) {
    const detailTryonUrl = page === "detail"
        ? String(detailTryOnState.finalOutputUrl || detailTryOnState.finalImageSrc || "").trim()
        : "";
    const studioCaptureUrl = page === "studio"
        ? String(studioState.captureItems?.[0]?.image_url || "").trim()
        : "";
    return {
        detail_tryon_url: detailTryonUrl,
        studio_capture_url: studioCaptureUrl,
        product_reference_url: String(product?.reference_image_url || "").trim(),
    };
}
function buildFitMateContextSnapshot() {
    const page = getFitMatePageName();
    const product = getCurrentFitMateProduct();
    return {
        source_page: page,
        source_label: getFitMateSourceLabel(page),
        source_url: getCurrentPageRelativeUrl(),
        selected_product: buildFitMateProductSnapshot(product),
        catalog: {
            current_category: String(catalogState.currentCategory || "all").trim().toLowerCase(),
            current_query: String(catalogState.currentQuery || "").trim(),
        },
        studio: page === "studio" ? buildFitMateStudioSnapshot() : null,
        images: buildFitMateReusableImagesSnapshot(page, product),
        updated_at: new Date().toISOString(),
    };
}
function refreshFitMateContextFromCurrentPage() {
    if (isFitMatePage()) return;
    saveFitMateContextSnapshot(buildFitMateContextSnapshot());
}
function saveFitMateContextSnapshot(snapshot) {
    assistantState.contextSnapshot = snapshot && typeof snapshot === "object" ? snapshot : null;
    if (!assistantState.contextSnapshot) {
        removeFitMateSharedItem(FITMATE_CONTEXT_STORAGE_KEY);
        return;
    }
    setFitMateSharedItem(FITMATE_CONTEXT_STORAGE_KEY, JSON.stringify(assistantState.contextSnapshot));
}
function loadFitMateContextSnapshot() {
    try {
        const raw = getFitMateSharedItem(FITMATE_CONTEXT_STORAGE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_) {
        return null;
    }
}
function saveFitMateStyleState(styleState) {
    assistantState.styleState = styleState && typeof styleState === "object" ? styleState : null;
    if (!assistantState.styleState) {
        removeFitMateSharedItem(FITMATE_STYLE_STORAGE_KEY);
        return;
    }
    setFitMateSharedItem(FITMATE_STYLE_STORAGE_KEY, JSON.stringify(assistantState.styleState));
}
function loadFitMateStyleState() {
    try {
        const raw = getFitMateSharedItem(FITMATE_STYLE_STORAGE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_) {
        return null;
    }
}
function getFitMateQueryContext() {
    const params = new URLSearchParams(window.location.search);
    const sourcePage = String(params.get("source") || "").trim().toLowerCase();
    const productCode = String(params.get("product") || "").trim();
    return {
        source_page: sourcePage,
        selected_product: productCode ? { code: productCode } : null,
    };
}
function resolveFitMateContextSnapshot() {
    const stored = loadFitMateContextSnapshot();
    const fromQuery = isFitMatePage() ? getFitMateQueryContext() : {};
    const merged = {
        ...(stored && typeof stored === "object" ? stored : {}),
        ...(fromQuery && typeof fromQuery === "object" ? fromQuery : {}),
    };
    if (merged?.selected_product?.code && Array.isArray(catalogState.items) && catalogState.items.length) {
        const matched = findCatalogItem(catalogState.items, merged.selected_product.code);
        if (matched) merged.selected_product = buildFitMateProductSnapshot(matched);
    }
    if (merged?.source_page) {
        merged.source_label = getFitMateSourceLabel(merged.source_page);
    }
    assistantState.contextSnapshot = merged && Object.keys(merged).length ? merged : null;
    if (assistantState.contextSnapshot) saveFitMateContextSnapshot(assistantState.contextSnapshot);
}
function getFitMateContextSnapshot() {
    if (assistantState.contextSnapshot) return assistantState.contextSnapshot;
    resolveFitMateContextSnapshot();
    return assistantState.contextSnapshot;
}
function openFitMateWorkspace() {
    const snapshot = isFitMatePage() ? (getFitMateContextSnapshot() || buildFitMateContextSnapshot()) : buildFitMateContextSnapshot();
    saveFitMateContextSnapshot(snapshot);
    const params = new URLSearchParams();
    if (snapshot?.source_page) params.set("source", snapshot.source_page);
    if (snapshot?.selected_product?.code) params.set("product", snapshot.selected_product.code);
    const target = `fitmate.html${params.toString() ? `?${params.toString()}` : ""}`;
    const popup = window.open(target, FITMATE_POPUP_WINDOW_NAME, FITMATE_POPUP_FEATURES);
    if (popup && !popup.closed) {
        assistantState.popupWindow = popup;
        popup.focus();
        return;
    }
    window.location.href = target;
}
function toggleChatbot() {
    const chatWindow = $("chatWindow");
    if (!chatWindow) return;
    setFitMateOpen(chatWindow.style.display === "none" || chatWindow.style.display === "");
}
function openModal() { const modal = $("infoModal"); if (modal) modal.style.display = "flex"; }
function closeModal() { const modal = $("infoModal"); if (modal) modal.style.display = "none"; }
function openLoginModal() { const modal = $("loginModal"); if (modal) modal.style.display = "flex"; }
function closeLoginModal() { const modal = $("loginModal"); if (modal) modal.style.display = "none"; }
function expandChatbot() {
    setFitMateExpanded(!assistantState.ui.expanded);
}
function clampFitMateSize(value, min, max) {
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return min;
    return Math.min(max, Math.max(min, Math.round(numeric)));
}
function getFitMateDefaultUiState() {
    return {
        open: false,
        expanded: false,
        width: FITMATE_DEFAULT_WIDTH,
        height: FITMATE_DEFAULT_HEIGHT,
    };
}
function getFitMateViewportBounds() {
    const widthMax = Math.min(FITMATE_MAX_WIDTH, Math.max(280, window.innerWidth - 24));
    const heightMax = Math.min(FITMATE_MAX_HEIGHT, Math.max(360, window.innerHeight - 120));
    return {
        width: widthMax,
        height: heightMax,
    };
}
function sanitizeFitMateUiState(ui) {
    const defaults = getFitMateDefaultUiState();
    const bounds = getFitMateViewportBounds();
    const expanded = !!ui?.expanded;
    const fallbackWidth = expanded ? FITMATE_EXPANDED_WIDTH : defaults.width;
    const fallbackHeight = expanded ? FITMATE_EXPANDED_HEIGHT : defaults.height;
    const minWidth = Math.min(FITMATE_MIN_WIDTH, bounds.width);
    const minHeight = Math.min(FITMATE_MIN_HEIGHT, bounds.height);
    return {
        open: !!ui?.open,
        expanded,
        width: clampFitMateSize(ui?.width ?? fallbackWidth, minWidth, bounds.width),
        height: clampFitMateSize(ui?.height ?? fallbackHeight, minHeight, bounds.height),
    };
}
function saveFitMateUiState() {
    try {
        sessionStorage.setItem(FITMATE_UI_STORAGE_KEY, JSON.stringify(assistantState.ui));
    } catch (_) {
        // ignore storage access issues
    }
}
function loadFitMateUiState() {
    try {
        const raw = sessionStorage.getItem(FITMATE_UI_STORAGE_KEY);
        if (!raw) return getFitMateDefaultUiState();
        return sanitizeFitMateUiState(JSON.parse(raw));
    } catch (_) {
        return getFitMateDefaultUiState();
    }
}
function applyFitMateWindowState() {
    const chatWindow = $("chatWindow");
    const toggle = document.querySelector("[data-fitmate-toggle]");
    const expandButton = document.querySelector("[data-fitmate-expand]");
    if (!chatWindow) return;
    chatWindow.classList.toggle("expanded", !!assistantState.ui.expanded);
    chatWindow.style.display = assistantState.ui.open ? "flex" : "none";
    chatWindow.style.width = `${assistantState.ui.width}px`;
    chatWindow.style.height = `${assistantState.ui.height}px`;
    if (toggle) toggle.setAttribute("aria-expanded", assistantState.ui.open ? "true" : "false");
    if (expandButton) {
        expandButton.textContent = assistantState.ui.expanded ? "Restore" : "Expand";
        expandButton.title = assistantState.ui.expanded ? "Restore default size" : "Expand";
    }
}
function setFitMateOpen(open) {
    assistantState.ui.open = !!open;
    applyFitMateWindowState();
    saveFitMateUiState();
    if (assistantState.ui.open) scrollFitMateToBottom();
}
function setFitMateExpanded(expanded) {
    const bounds = getFitMateViewportBounds();
    const minWidth = Math.min(FITMATE_MIN_WIDTH, bounds.width);
    const minHeight = Math.min(FITMATE_MIN_HEIGHT, bounds.height);
    assistantState.ui.expanded = !!expanded;
    assistantState.ui.width = clampFitMateSize(expanded ? FITMATE_EXPANDED_WIDTH : FITMATE_DEFAULT_WIDTH, minWidth, bounds.width);
    assistantState.ui.height = clampFitMateSize(expanded ? FITMATE_EXPANDED_HEIGHT : FITMATE_DEFAULT_HEIGHT, minHeight, bounds.height);
    applyFitMateWindowState();
    saveFitMateUiState();
}
function saveFitMateHistory() {
    const trimmed = assistantState.history.slice(-FITMATE_MAX_HISTORY_ITEMS);
    assistantState.history = trimmed;
    setFitMateSharedItem(FITMATE_HISTORY_STORAGE_KEY, JSON.stringify(trimmed));
}
function loadFitMateHistory() {
    try {
        const raw = getFitMateSharedItem(FITMATE_HISTORY_STORAGE_KEY);
        if (!raw) return [];
        const parsed = JSON.parse(raw);
        return Array.isArray(parsed) ? parsed : [];
    } catch (_) {
        return [];
    }
}
function recordFitMateEntry(entry) {
    if (!entry || typeof entry !== "object") return;
    assistantState.history.push(entry);
    saveFitMateHistory();
}
function clearFitMateMessages() {
    const container = getChatMessagesElement();
    if (container) container.innerHTML = "";
}
function renderFitMateHistoryEntry(entry) {
    if (!entry || typeof entry !== "object") return;
    if (entry.type === "recommendations") {
        appendFitMateRecommendations(entry.items, entry.heading, false);
        return;
    }
    if (entry.type === "style_result") {
        appendFitMateStyleResult(entry.payload, false);
        return;
    }
    appendFitMateMessage(entry.role, entry.text, false);
}
function restoreFitMateHistory(persist = true) {
    clearFitMateMessages();
    const history = assistantState.history.length ? assistantState.history : [{ type: "message", role: "assistant", text: FITMATE_DEFAULT_GREETING }];
    assistantState.history = history.slice(-FITMATE_MAX_HISTORY_ITEMS);
    history.forEach((entry) => renderFitMateHistoryEntry(entry));
    if (persist) saveFitMateHistory();
    scrollFitMateToBottom();
}
function resetFitMateConversation() {
    assistantState.sessionId = "";
    assistantState.history = [{ type: "message", role: "assistant", text: FITMATE_DEFAULT_GREETING }];
    removeFitMateSharedItem(FITMATE_SESSION_STORAGE_KEY);
    saveFitMateHistory();
    restoreFitMateHistory();
    setChatStatus("Conversation cleared.", "ok");
}
function createFitMateWidgetMarkup() {
    return `
        <div class="chatbot-icon" data-fitmate-toggle aria-expanded="false" role="button" tabindex="0">FitMate</div>
        <div class="chat-window" id="chatWindow">
            <div class="chat-header">
                <span>FitMate AI Support</span>
                <div class="chat-header-actions">
                    <button type="button" class="chat-header-btn" data-fitmate-reset title="Clear conversation">Reset</button>
                    <button type="button" class="chat-header-btn" data-fitmate-open-page title="Open workspace">Open</button>
                    <button type="button" class="chat-header-btn" data-fitmate-close title="Close">Close</button>
                </div>
            </div>
            <div id="chatMessages" class="chat-messages"></div>
            <div id="chatStatus" class="chat-status-copy" hidden></div>
            <div class="quick-replies">
                <button class="quick-btn" data-fitmate-action="recommend-body">Recommend by body type</button>
                <button class="quick-btn" data-fitmate-action="recommend-outfit">Find similar outfit</button>
                <button class="quick-btn" data-fitmate-open-style>Review outfit image</button>
            </div>
            <div class="chat-input">
                <input id="chatTextInput" type="text" placeholder="Type your message...">
                <button id="chatSendButton" class="chat-send-btn">Send</button>
            </div>
            <button type="button" class="chat-resize-handle" data-fitmate-resize aria-label="Resize FitMate"></button>
        </div>
    `;
}
function mountFitMateWidget() {
    let container = document.querySelector(".chatbot-container");
    if (!container) {
        container = document.createElement("div");
        container.className = "chatbot-container";
        document.body.appendChild(container);
    }
    container.innerHTML = createFitMateWidgetMarkup();
}
function bindFitMateResizeHandle() {
    const handle = document.querySelector("[data-fitmate-resize]");
    if (!handle || handle.dataset.bound) return;
    handle.dataset.bound = "1";

    const onPointerMove = (event) => {
        if (!assistantState.resize.active) return;
        const bounds = getFitMateViewportBounds();
        const minWidth = Math.min(FITMATE_MIN_WIDTH, bounds.width);
        const minHeight = Math.min(FITMATE_MIN_HEIGHT, bounds.height);
        assistantState.ui.width = clampFitMateSize(assistantState.resize.startWidth + (event.clientX - assistantState.resize.startX), minWidth, bounds.width);
        assistantState.ui.height = clampFitMateSize(assistantState.resize.startHeight + (event.clientY - assistantState.resize.startY), minHeight, bounds.height);
        assistantState.ui.expanded = false;
        applyFitMateWindowState();
    };
    const stopResize = () => {
        if (!assistantState.resize.active) return;
        assistantState.resize.active = false;
        document.body.classList.remove("fitmate-resizing");
        saveFitMateUiState();
        window.removeEventListener("pointermove", onPointerMove);
        window.removeEventListener("pointerup", stopResize);
        window.removeEventListener("pointercancel", stopResize);
    };

    handle.addEventListener("pointerdown", (event) => {
        if (window.innerWidth <= 768) return;
        const chatWindow = $("chatWindow");
        if (!chatWindow) return;
        event.preventDefault();
        assistantState.resize.active = true;
        assistantState.resize.startX = event.clientX;
        assistantState.resize.startY = event.clientY;
        assistantState.resize.startWidth = Math.round(chatWindow.getBoundingClientRect().width);
        assistantState.resize.startHeight = Math.round(chatWindow.getBoundingClientRect().height);
        assistantState.ui.open = true;
        document.body.classList.add("fitmate-resizing");
        window.addEventListener("pointermove", onPointerMove);
        window.addEventListener("pointerup", stopResize);
        window.addEventListener("pointercancel", stopResize);
    });
}
function bindFitMateChrome() {
    const toggle = document.querySelector("[data-fitmate-toggle]");
    const close = document.querySelector("[data-fitmate-close]");
    const reset = document.querySelector("[data-fitmate-reset]");

    if (toggle && !toggle.dataset.bound) {
        toggle.dataset.bound = "1";
        toggle.addEventListener("click", () => toggleChatbot());
        toggle.addEventListener("keydown", (event) => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                toggleChatbot();
            }
        });
    }
    if (close && !close.dataset.bound) {
        close.dataset.bound = "1";
        close.addEventListener("click", () => setFitMateOpen(false));
    }
    if (reset && !reset.dataset.bound) {
        reset.dataset.bound = "1";
        reset.addEventListener("click", () => resetFitMateConversation());
    }
    bindFitMateResizeHandle();
}
function bindFitMateOpenPageTriggers() {
    document.querySelectorAll("[data-fitmate-open-page]").forEach((trigger) => {
        if (trigger.dataset.bound) return;
        trigger.dataset.bound = "1";
        trigger.addEventListener("click", (event) => {
            event.preventDefault();
            openFitMateWorkspace();
        });
    });
    document.querySelectorAll("[data-fitmate-open-style]").forEach((trigger) => {
        if (trigger.dataset.bound) return;
        trigger.dataset.bound = "1";
        trigger.addEventListener("click", (event) => {
            event.preventDefault();
            openFitMateWorkspace();
            setChatStatus("Open the workspace to upload an outfit image.", "ok");
        });
    });
}
function bindFitMateViewportResize() {
    if (assistantState.viewportBound) return;
    assistantState.viewportBound = true;
    window.addEventListener("resize", () => {
        assistantState.ui = sanitizeFitMateUiState(assistantState.ui);
        applyFitMateWindowState();
        saveFitMateUiState();
    });
}
function syncFitMateSharedStateFromStorage(options = {}) {
    const nextSessionId = String(getFitMateSharedItem(FITMATE_SESSION_STORAGE_KEY) || "").trim();
    const nextHistory = loadFitMateHistory();
    const nextContext = loadFitMateContextSnapshot();
    const nextStyleState = loadFitMateStyleState();

    assistantState.sessionId = nextSessionId;
    if (Array.isArray(nextHistory)) assistantState.history = nextHistory;
    assistantState.contextSnapshot = nextContext;
    assistantState.styleState = nextStyleState;

    if (options.restoreHistory !== false) restoreFitMateHistory(false);
    if (options.renderContext !== false) renderFitMateWorkspaceContext();
    renderFitMateStylePanel();
}
function bindFitMateSharedStorageSync() {
    if (window.__fitmateStorageSyncBound) return;
    window.__fitmateStorageSyncBound = true;
    window.addEventListener("storage", (event) => {
        const key = String(event.key || "");
        if (![FITMATE_SESSION_STORAGE_KEY, FITMATE_HISTORY_STORAGE_KEY, FITMATE_CONTEXT_STORAGE_KEY, FITMATE_STYLE_STORAGE_KEY].includes(key)) return;
        syncFitMateSharedStateFromStorage();
    });
}
function hydrateFitMateState() {
    if (assistantState.hydrated) return;
    assistantState.ui = loadFitMateUiState();
    assistantState.history = loadFitMateHistory();
    assistantState.contextSnapshot = loadFitMateContextSnapshot();
    assistantState.styleState = loadFitMateStyleState();
    assistantState.hydrated = true;
}
function getFitMatePageName() {
    if (isFitMatePage()) return "fitmate";
    if (isDetailPage()) return "detail";
    if (isStudioPage()) return "studio";
    if (isIndexPage()) return "catalog";
    return "general";
}
function getCurrentFitMateProduct() {
    if (isFitMatePage()) {
        const snapshot = getFitMateContextSnapshot();
        return snapshot?.selected_product || null;
    }
    if (isDetailPage()) return currentDetailProduct;
    if (isStudioPage()) return studioState.selectedProductPreset;
    return resolveCatalogSelectedProduct();
}
function getFitMateReusableStyleCandidate() {
    const snapshot = getFitMateContextSnapshot();
    const images = snapshot?.images && typeof snapshot.images === "object" ? snapshot.images : {};
    const detailTryonUrl = String(images.detail_tryon_url || "").trim();
    if (detailTryonUrl) {
        return {
            source_type: "detail_tryon",
            preview_url: detailTryonUrl,
            user_outfit_url: detailTryonUrl,
            label: "Current detail try-on result",
        };
    }
    const studioCaptureUrl = String(images.studio_capture_url || "").trim();
    if (studioCaptureUrl) {
        return {
            source_type: "studio_capture",
            preview_url: studioCaptureUrl,
            user_outfit_url: studioCaptureUrl,
            label: "Latest studio capture",
        };
    }
    return null;
}
function ensureFitMateStyleSelection() {
    if (assistantState.styleState && (assistantState.styleState.asset_id || assistantState.styleState.user_outfit_url)) {
        return assistantState.styleState;
    }
    const candidate = getFitMateReusableStyleCandidate();
    if (candidate) {
        saveFitMateStyleState({
            ...candidate,
            updated_at: new Date().toISOString(),
        });
    }
    return assistantState.styleState;
}
function ensureFitMateSessionId() {
    if (assistantState.sessionId) return assistantState.sessionId;
    try {
        const cached = getFitMateSharedItem(FITMATE_SESSION_STORAGE_KEY);
        if (cached && cached.trim()) {
            assistantState.sessionId = cached.trim();
            return assistantState.sessionId;
        }
    } catch (_) {
        // ignore storage access issues
    }
    const generated = (window.crypto?.randomUUID?.() || `${Date.now()}_${Math.random().toString(16).slice(2)}`).replace(/[^a-zA-Z0-9_-]+/g, "");
    assistantState.sessionId = generated;
    setFitMateSharedItem(FITMATE_SESSION_STORAGE_KEY, generated);
    return assistantState.sessionId;
}
function getChatMessagesElement() {
    return $("chatMessages") || document.querySelector(".chat-messages");
}
function scrollFitMateToBottom() {
    const container = getChatMessagesElement();
    if (!container) return;
    container.scrollTop = container.scrollHeight;
}
function openChatbotWindow() {
    setFitMateOpen(true);
}
function setChatStatus(message, tone = "info") {
    const status = $("chatStatus");
    if (!status) return;
    const text = String(message || "").trim();
    status.hidden = !text;
    status.textContent = text;
    status.classList.toggle("is-error", tone === "error");
    status.classList.toggle("is-ok", tone === "ok");
}
function setFitMateLoading(active) {
    assistantState.loading = !!active;
    if ($("chatSendButton")) {
        $("chatSendButton").disabled = !!active;
        $("chatSendButton").textContent = active ? "..." : "Send";
    }
    if ($("chatTextInput")) $("chatTextInput").disabled = !!active;
    document.querySelectorAll("[data-fitmate-action]").forEach((button) => { button.disabled = !!active; });
    document.querySelectorAll("[data-fitmate-style-action]").forEach((button) => { button.disabled = !!active; });
    ["fitmateStyleUploadButton", "fitmateStyleUseContextButton", "fitmateStyleClearButton"].forEach((id) => {
        if ($(id)) $(id).disabled = !!active;
    });
}
function appendFitMateMessage(role, text, persist = true) {
    const container = getChatMessagesElement();
    if (!container) return;
    const normalizedText = String(text || "").trim();
    if (!normalizedText) return;
    const message = document.createElement("div");
    message.className = `chat-message is-${role === "user" ? "user" : "assistant"}`;
    const bubble = document.createElement("div");
    bubble.className = "chat-bubble";
    bubble.textContent = normalizedText;
    message.appendChild(bubble);
    container.appendChild(message);
    if (persist) recordFitMateEntry({ type: "message", role: role === "user" ? "user" : "assistant", text: normalizedText });
    scrollFitMateToBottom();
}
function appendFitMateRecommendations(items, heading = "Recommended Products", persist = true) {
    const container = getChatMessagesElement();
    const recommendations = Array.isArray(items) ? items.filter(Boolean) : [];
    if (!container || !recommendations.length) return;

    const block = document.createElement("div");
    block.className = "chat-message is-assistant";

    const bubble = document.createElement("div");
    bubble.className = "chat-bubble";
    const title = document.createElement("strong");
    title.textContent = heading;
    bubble.appendChild(title);

    const list = document.createElement("div");
    list.className = "chat-recommendations";

    recommendations.forEach((item) => {
        const card = document.createElement("a");
        card.className = "chat-recommendation-card";
        card.href = `detail.html?code=${encodeURIComponent(String(item.product_code || ""))}`;
        card.addEventListener("click", () => {
            void sendTelemetryEvent("fs.shop.recommendation_clicked", {
                recommendation_name: String(item.name || "").trim(),
                reason: String(item.reason || item.summary || "").trim(),
            }, {
                selectedProductCode: String(item.product_code || "").trim(),
                page: isFitMatePage() ? "fitmate" : getCurrentPageName(),
                sessionId: getTelemetryEventSessionId(),
            });
        });

        const imageSrc = String(item.thumbnail_url || "").trim();
        const img = document.createElement("img");
        img.alt = String(item.name || item.product_code || "Product");
        if (imageSrc) {
            img.src = imageSrc;
        } else {
            img.src = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='64' height='78'%3E%3Crect width='64' height='78' fill='%23f3f3f3'/%3E%3C/svg%3E";
        }
        card.appendChild(img);

        const copy = document.createElement("div");
        copy.className = "chat-recommendation-copy";

        const name = document.createElement("strong");
        name.textContent = String(item.name || item.product_code || "Product");
        copy.appendChild(name);

        const code = document.createElement("span");
        code.textContent = String(item.product_code || "").trim();
        copy.appendChild(code);

        const reason = document.createElement("p");
        reason.textContent = String(item.reason || item.summary || "").trim();
        copy.appendChild(reason);

        card.appendChild(copy);
        list.appendChild(card);
    });

    bubble.appendChild(list);
    block.appendChild(bubble);
    container.appendChild(block);
    if (persist) {
        recordFitMateEntry({
            type: "recommendations",
            heading: String(heading || "Recommended Products").trim(),
            items: recommendations.map((item) => ({
                product_code: String(item?.product_code || "").trim(),
                name: String(item?.name || "").trim(),
                reason: String(item?.reason || item?.summary || "").trim(),
                summary: String(item?.summary || "").trim(),
                thumbnail_url: String(item?.thumbnail_url || "").trim(),
            })).filter((item) => item.product_code),
        });
    }
    scrollFitMateToBottom();
}
function buildFitMateStyleSummaryText(stylePayload) {
    const review = stylePayload?.review && typeof stylePayload.review === "object" ? stylePayload.review : {};
    const tpo = stylePayload?.tpo && typeof stylePayload.tpo === "object" ? stylePayload.tpo : {};
    const primary = Array.isArray(tpo.primary) && tpo.primary.length ? tpo.primary[0] : null;
    const minimalChange = stylePayload?.minimal_change && typeof stylePayload.minimal_change === "object" ? stylePayload.minimal_change : null;
    const lines = [];
    if (Number.isFinite(Number(review.style_score))) lines.push(`Style score ${Number(review.style_score).toFixed(1)}/10`);
    if (review.one_line) lines.push(String(review.one_line).trim());
    if (primary?.label) lines.push(`Best fit: ${String(primary.label).trim()}`);
    if (minimalChange?.name) lines.push(`Minimal change: ${String(minimalChange.name).trim()}`);
    else if (minimalChange?.reason) lines.push(`Minimal change: ${String(minimalChange.reason).trim()}`);
    return lines.filter(Boolean).join("\n");
}
function appendFitMateStyleResult(stylePayload, persist = true) {
    const payload = stylePayload && typeof stylePayload === "object" ? stylePayload : {};
    if (!Object.keys(payload).length) return;
    if (!isFitMatePage()) {
        const summary = buildFitMateStyleSummaryText(payload);
        if (summary) appendFitMateMessage("assistant", summary, false);
        if (persist) recordFitMateEntry({ type: "style_result", payload });
        return;
    }

    const container = getChatMessagesElement();
    if (!container) return;

    const review = payload.review && typeof payload.review === "object" ? payload.review : {};
    const tpo = payload.tpo && typeof payload.tpo === "object" ? payload.tpo : {};
    const minimalChange = payload.minimal_change && typeof payload.minimal_change === "object" ? payload.minimal_change : null;

    const block = document.createElement("div");
    block.className = "chat-message is-assistant";

    const bubble = document.createElement("div");
    bubble.className = "chat-bubble chat-style-review";

    const title = document.createElement("strong");
    title.className = "chat-style-review-title";
    title.textContent = "Style / TPO Review";
    bubble.appendChild(title);

    const score = Number(review.style_score);
    if (Number.isFinite(score)) {
        const scoreLine = document.createElement("p");
        scoreLine.className = "chat-style-review-line";
        scoreLine.textContent = `Style score ${score.toFixed(1)}/10`;
        bubble.appendChild(scoreLine);
    }
    if (review.one_line) {
        const summary = document.createElement("p");
        summary.className = "chat-style-review-summary";
        summary.textContent = String(review.one_line).trim();
        bubble.appendChild(summary);
    }

    const bucketMap = [
        { key: "primary", label: "Best fit" },
        { key: "secondary", label: "Also works" },
        { key: "avoid", label: "Less ideal" },
    ];
    bucketMap.forEach(({ key, label }) => {
        const items = Array.isArray(tpo[key]) ? tpo[key].filter(Boolean) : [];
        if (!items.length) return;
        const section = document.createElement("div");
        section.className = "chat-style-review-section";
        const heading = document.createElement("span");
        heading.className = "chat-style-review-section-label";
        heading.textContent = label;
        section.appendChild(heading);
        items.slice(0, 2).forEach((item) => {
            const line = document.createElement("p");
            line.className = "chat-style-review-line";
            line.textContent = `${String(item.label || "").trim()}: ${String(item.reason || "").trim()}`;
            section.appendChild(line);
        });
        bubble.appendChild(section);
    });

    const strengths = Array.isArray(review.strengths) ? review.strengths.filter(Boolean).slice(0, 2) : [];
    if (strengths.length) {
        const section = document.createElement("div");
        section.className = "chat-style-review-section";
        const heading = document.createElement("span");
        heading.className = "chat-style-review-section-label";
        heading.textContent = "Strengths";
        section.appendChild(heading);
        strengths.forEach((item) => {
            const line = document.createElement("p");
            line.className = "chat-style-review-line";
            line.textContent = String(item).trim();
            section.appendChild(line);
        });
        bubble.appendChild(section);
    }

    const cautions = Array.isArray(review.cautions) ? review.cautions.filter(Boolean).slice(0, 2) : [];
    if (cautions.length) {
        const section = document.createElement("div");
        section.className = "chat-style-review-section";
        const heading = document.createElement("span");
        heading.className = "chat-style-review-section-label";
        heading.textContent = "Cautions";
        section.appendChild(heading);
        cautions.forEach((item) => {
            const line = document.createElement("p");
            line.className = "chat-style-review-line";
            line.textContent = String(item).trim();
            section.appendChild(line);
        });
        bubble.appendChild(section);
    }

    if (minimalChange) {
        const section = document.createElement("div");
        section.className = "chat-style-review-section";
        const heading = document.createElement("span");
        heading.className = "chat-style-review-section-label";
        heading.textContent = "Minimal change";
        section.appendChild(heading);

        const reasonLine = document.createElement("p");
        reasonLine.className = "chat-style-review-line";
        reasonLine.textContent = String(minimalChange.reason || "").trim() || "One targeted item can improve the balance.";
        section.appendChild(reasonLine);

        if (minimalChange.product_code) {
            const card = document.createElement("a");
            card.className = "chat-style-product-card";
            card.href = `detail.html?code=${encodeURIComponent(String(minimalChange.product_code || ""))}`;

            const img = document.createElement("img");
            img.alt = String(minimalChange.name || minimalChange.product_code || "Product");
            img.src = String(minimalChange.thumbnail_url || "").trim() || "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='64' height='78'%3E%3Crect width='64' height='78' fill='%23f3f3f3'/%3E%3C/svg%3E";
            card.appendChild(img);

            const copy = document.createElement("div");
            copy.className = "chat-style-product-copy";
            copy.innerHTML = `
                <strong>${escapeHtml(String(minimalChange.name || minimalChange.product_code || "Product"))}</strong>
                <span>${escapeHtml(String(minimalChange.product_code || ""))}</span>
                <p>${escapeHtml(String(minimalChange.summary || minimalChange.expected_effect || "").trim())}</p>
            `;
            card.appendChild(copy);
            section.appendChild(card);
        }
        bubble.appendChild(section);
    }

    block.appendChild(bubble);
    container.appendChild(block);
    if (persist) recordFitMateEntry({ type: "style_result", payload });
    scrollFitMateToBottom();
}
function resolveCatalogSelectedProduct() {
    const query = String(catalogState.currentQuery || "").trim();
    if (!query) return null;
    return findCatalogItem(catalogState.items, query);
}
function buildFitMateContext() {
    const page = getFitMatePageName();
    const selectedProduct = getCurrentFitMateProduct();
    const snapshot = page === "fitmate" ? getFitMateContextSnapshot() : null;
    const categoryFromPage = page === "catalog"
        ? String(catalogState.currentCategory || "all").trim().toLowerCase()
        : String(selectedProduct?.category || snapshot?.catalog?.current_category || "all").trim().toLowerCase();
    const context = {
        page,
        current_category: categoryFromPage,
        current_query: String(page === "fitmate" ? snapshot?.catalog?.current_query || "" : catalogState.currentQuery || "").trim(),
        category: categoryFromPage,
    };
    if (selectedProduct?.code) context.selected_product_code = selectedProduct.code;
    if (selectedProduct?.name) context.selected_product_name = selectedProduct.name;
    if (selectedProduct?.summary) context.selected_product_summary = selectedProduct.summary;
    if (page === "studio") {
        context.body_shape = String($("bodyTop1")?.textContent || "").trim();
        context.face_shape = String($("faceTop1")?.textContent || "").trim();
        context.emotion = String($("emotionTop1")?.textContent || "").trim();
        context.manual_prompt = String($("rtPrompt")?.value || "").trim();
    }
    if (page === "fitmate" && snapshot) {
        context.source_page = String(snapshot.source_page || "").trim();
        context.source_url = String(snapshot.source_url || "").trim();
        context.body_shape = String(snapshot?.studio?.body_shape || "").trim();
        context.face_shape = String(snapshot?.studio?.face_shape || "").trim();
        context.emotion = String(snapshot?.studio?.emotion || "").trim();
        context.manual_prompt = String(snapshot?.studio?.manual_prompt || "").trim();
    }
    return context;
}
function buildFitMateChatPayload(message) {
    const selectedProduct = getCurrentFitMateProduct();
    return {
        message: String(message || "").trim(),
        session_id: ensureFitMateSessionId(),
        page: getFitMatePageName(),
        selected_product_code: selectedProduct?.code || "",
        context: buildFitMateContext(),
    };
}
function buildFitMateRecommendPayload(mode = "single") {
    const selectedProduct = getCurrentFitMateProduct();
    const page = getFitMatePageName();
    const snapshot = page === "fitmate" ? getFitMateContextSnapshot() : null;
    const category = page === "catalog"
        ? String(catalogState.currentCategory || "all").trim().toLowerCase()
        : String(selectedProduct?.category || snapshot?.catalog?.current_category || "all").trim().toLowerCase();
    const queryText = String(page === "fitmate" ? snapshot?.catalog?.current_query || "" : catalogState.currentQuery || "").trim();
    let query = queryText;
    if (!query) {
        if (selectedProduct?.name) {
            query = mode === "outfit" ? `Find outfit ideas around ${selectedProduct.name}` : `Recommend products related to ${selectedProduct.name}`;
        } else if (category && category !== "all") {
            query = mode === "outfit" ? `Recommend outfit combinations for ${category} items` : `Recommend versatile ${category} products`;
        } else {
            query = mode === "outfit" ? "Recommend versatile outfit combinations" : "Recommend versatile products";
        }
    }
    return {
        query,
        mode,
        top_k: 3,
        session_id: ensureFitMateSessionId(),
        selected_product_code: selectedProduct?.code || "",
        context: buildFitMateContext(),
    };
}
function buildFitMateOrchestratePayload(message) {
    const selectedProduct = getCurrentFitMateProduct();
    return {
        message: String(message || "").trim(),
        session_id: ensureFitMateSessionId(),
        page: getFitMatePageName(),
        selected_product_code: selectedProduct?.code || "",
        context: buildFitMateContext(),
        top_k: 3,
    };
}
function getFitMateSelectedStyleSource() {
    const current = assistantState.styleState && typeof assistantState.styleState === "object" ? assistantState.styleState : null;
    if (current && (current.asset_id || current.user_outfit_url)) return current;
    return ensureFitMateStyleSelection();
}
function buildFitMateStylePayload(message) {
    const selectedProduct = getCurrentFitMateProduct();
    const selectedStyle = getFitMateSelectedStyleSource();
    const images = {};
    if (selectedStyle?.asset_id) images.user_outfit_asset_id = String(selectedStyle.asset_id).trim();
    if (!images.user_outfit_asset_id && selectedStyle?.user_outfit_url) images.user_outfit_url = String(selectedStyle.user_outfit_url).trim();
    if (selectedProduct?.reference_image_url) images.product_url = String(selectedProduct.reference_image_url).trim();

    return {
        message: String(message || "").trim(),
        session_id: ensureFitMateSessionId(),
        page: getFitMatePageName(),
        selected_product_code: selectedProduct?.code || "",
        context: buildFitMateContext(),
        images,
    };
}
function renderFitMateStylePanel() {
    const previewImage = $("fitmateStylePreviewImage");
    const previewEmpty = $("fitmateStylePreviewEmpty");
    const previewMeta = $("fitmateStylePreviewMeta");
    const previewHint = $("fitmateStylePreviewHint");
    const useContextButton = $("fitmateStyleUseContextButton");
    const selectedStyle = getFitMateSelectedStyleSource();
    const reusable = getFitMateReusableStyleCandidate();

    if (!previewImage || !previewEmpty || !previewMeta || !previewHint) return;

    if (useContextButton) {
        useContextButton.disabled = !reusable;
        useContextButton.textContent = reusable ? `Use ${reusable.label}` : "Use Current Result";
    }

    if (!selectedStyle) {
        previewImage.hidden = true;
        previewImage.removeAttribute("src");
        previewEmpty.hidden = false;
        previewMeta.textContent = "No image selected";
        previewHint.textContent = reusable
            ? `You can review ${reusable.label.toLowerCase()} or upload a separate outfit photo.`
            : "Upload an outfit image or move from Detail / Studio after generating a result.";
        return;
    }

    previewImage.hidden = false;
    previewImage.src = String(selectedStyle.preview_url || "").trim();
    previewEmpty.hidden = true;
    previewMeta.textContent = String(selectedStyle.label || "Selected review image").trim();
    previewHint.textContent = selectedStyle.asset_id
        ? "Uploaded image ready for style and TPO review."
        : "Current page result is selected for review.";
}
async function uploadFitMateStyleImage(file) {
    if (!file) return null;
    void sendTelemetryEvent("fs.fit.style_upload_requested", {
        filename: String(file.name || "style-image").trim(),
        mime_type: String(file.type || "").trim(),
        byte_size: Number(file.size) || 0,
    }, {
        sessionId: getTelemetryEventSessionId(),
        page: isFitMatePage() ? "fitmate" : getCurrentPageName(),
    });
    const form = new FormData();
    form.append("image", file, file.name || "style-image");
    form.append("session_id", getTelemetryEventSessionId());
    form.append("source_page", isFitMatePage() ? "fitmate" : getCurrentPageName());
    form.append("selected_product_code", getCurrentSelectedProductCode());
    form.append("anonymous_id", getTelemetryAnonymousId());
    form.append("locale", String(navigator.language || "ko-KR").trim());
    form.append("language", String(String(navigator.language || "").split("-")[0] || "unknown").trim().toLowerCase());
    const response = await fetch(apiUrl("assistant", "/v1/assistant/uploads/style-image"), {
        method: "POST",
        body: form,
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok || !body?.ok || !body?.data?.asset_id) {
        throw new Error(body?.error?.message || `HTTP ${response.status}`);
    }
    const uploadedState = {
        source_type: "upload",
        asset_id: String(body.data.asset_id).trim(),
        preview_url: String(body.data.image_url || "").trim(),
        user_outfit_url: "",
        label: file.name || "Uploaded outfit image",
        width: Number(body.data.width) || 0,
        height: Number(body.data.height) || 0,
        updated_at: new Date().toISOString(),
    };
    saveFitMateStyleState(uploadedState);
    renderFitMateStylePanel();
    return uploadedState;
}
function selectFitMateReusableImage() {
    const reusable = getFitMateReusableStyleCandidate();
    if (!reusable) return null;
    const nextState = {
        ...reusable,
        updated_at: new Date().toISOString(),
    };
    saveFitMateStyleState(nextState);
    renderFitMateStylePanel();
    return nextState;
}
function clearFitMateStyleSelection() {
    saveFitMateStyleState(null);
    renderFitMateStylePanel();
}
function appendFitMateStyleSummary(stylePayload) {
    if (!stylePayload || typeof stylePayload !== "object") return;
    const normalized = stylePayload.review && typeof stylePayload.review === "object" ? stylePayload : { review: stylePayload };
    const lines = [];
    const review = normalized.review && typeof normalized.review === "object" ? normalized.review : {};
    const score = Number(review.style_score);
    if (Number.isFinite(score)) lines.push(`Style score ${score.toFixed(1)}/10`);
    if (review.one_line) lines.push(String(review.one_line).trim());
    const strengths = Array.isArray(review.strengths) ? review.strengths.filter(Boolean).slice(0, 2) : [];
    if (strengths.length) lines.push(`Strengths: ${strengths.join(", ")}`);
    const cautions = Array.isArray(review.cautions) ? review.cautions.filter(Boolean).slice(0, 2) : [];
    if (cautions.length) lines.push(`Cautions: ${cautions.join(", ")}`);
    if (!lines.length) return;
    appendFitMateMessage("assistant", lines.join("\n"));
}
function renderFitMateOrchestrateData(data, meta) {
    const payload = data && typeof data === "object" ? data : {};
    const intent = String(payload.intent || meta?.intent || "chat").trim().toLowerCase();
    const reply = String(payload.reply || "").trim();
    if (payload.session_id) assistantState.sessionId = String(payload.session_id).trim();
    if (reply) appendFitMateMessage("assistant", reply);
    if (payload.style && (intent === "style" || intent === "hybrid")) appendFitMateStyleSummary(payload.style);
    if (Array.isArray(payload.recommendations) && payload.recommendations.length) {
        const heading = intent === "hybrid" ? "Hybrid Recommendations" : "Recommended Products";
        appendFitMateRecommendations(payload.recommendations, heading);
    }
    const source = String(meta?.source || "llm").trim();
    const tone = source === "fallback" ? "error" : "ok";
    const statusMessage = intent === "recommend"
        ? "Context-aware recommendations loaded."
        : intent === "hybrid"
            ? "Hybrid analysis complete."
            : intent === "style"
                ? "Style analysis complete."
                : "FitMate reply ready.";
    setChatStatus(source === "fallback" ? "Fallback reply used." : statusMessage, tone);
}
async function sendFitMateChatMessage(message) {
    const trimmed = String(message || "").trim();
    if (!trimmed || assistantState.loading) return;
    openChatbotWindow();
    appendFitMateMessage("user", trimmed);
    setFitMateLoading(true);
    setChatStatus("FitMate is thinking...");

    try {
        const route = isFitMatePage() ? "/v1/assistant/orchestrate" : "/v1/assistant/chat";
        const response = await fetch(apiUrl("assistant", route), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(isFitMatePage() ? buildFitMateOrchestratePayload(trimmed) : buildFitMateChatPayload(trimmed)),
        });
        const body = await response.json().catch(() => ({}));
        if (!response.ok || !body?.ok || !body?.data) {
            throw new Error(body?.error?.message || `HTTP ${response.status}`);
        }
        ensureFitMateSessionId();
        if (isFitMatePage()) {
            renderFitMateOrchestrateData(body.data, body.meta);
        } else {
            if (body?.data?.session_id) assistantState.sessionId = String(body.data.session_id).trim();
            appendFitMateMessage("assistant", body.data.reply);
            setChatStatus(body?.meta?.source === "fallback" ? "Fallback reply used." : "FitMate reply ready.", body?.meta?.source === "fallback" ? "error" : "ok");
        }
    } catch (error) {
        appendFitMateMessage("assistant", "현재 FitMate 응답이 지연되고 있습니다. 상품명이나 상품 코드를 검색해보세요.");
        setChatStatus(`Chat failed: ${error.message || error}`, "error");
    } finally {
        setFitMateLoading(false);
    }
}
async function requestFitMateRecommendations(mode = "single", heading = "Recommended Products") {
    if (assistantState.loading) return;
    openChatbotWindow();
    setFitMateLoading(true);
    setChatStatus("Preparing recommendations...");

    try {
        const response = await fetch(apiUrl("assistant", "/v1/assistant/recommend"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(buildFitMateRecommendPayload(mode)),
        });
        const body = await response.json().catch(() => ({}));
        if (!response.ok || !body?.ok || !Array.isArray(body?.data?.recommendations)) {
            throw new Error(body?.error?.message || `HTTP ${response.status}`);
        }
        const reply = String(body?.data?.reply || "").trim();
        if (reply) appendFitMateMessage("assistant", reply);
        if (body.data.recommendations.length) {
            appendFitMateRecommendations(body.data.recommendations, heading);
            setChatStatus(body?.meta?.source === "fallback" ? "Fallback recommendations loaded." : "Recommendations loaded.", body?.meta?.source === "fallback" ? "error" : "ok");
        } else {
            appendFitMateMessage("assistant", "지금 보여드릴 추천 상품이 없습니다. 다른 검색어나 카테고리로 다시 시도해보세요.");
            setChatStatus("No recommendations available.", "error");
        }
    } catch (error) {
        appendFitMateMessage("assistant", "현재 AI 추천이 지연되고 있어 추천을 불러오지 못했습니다.");
        setChatStatus(`Recommendation failed: ${error.message || error}`, "error");
    } finally {
        setFitMateLoading(false);
    }
}
async function sendFitMateStyleReview(message) {
    const trimmed = String(message || "").trim();
    if (!trimmed || assistantState.loading) return;
    if (!isFitMatePage()) {
        openFitMateWorkspace();
        return;
    }

    const selectedStyle = getFitMateSelectedStyleSource();
    if (!selectedStyle || (!selectedStyle.asset_id && !selectedStyle.user_outfit_url)) {
        setChatStatus("Select an outfit image or reuse the current page result first.", "error");
        return;
    }

    appendFitMateMessage("user", trimmed);
    setFitMateLoading(true);
    setChatStatus("Reviewing the selected look...");

    try {
        const response = await fetch(apiUrl("assistant", "/v1/assistant/style"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(buildFitMateStylePayload(trimmed)),
        });
        const body = await response.json().catch(() => ({}));
        if (!response.ok || !body?.ok || !body?.data) {
            throw new Error(body?.error?.message || `HTTP ${response.status}`);
        }
        if (body?.meta?.session_id) assistantState.sessionId = String(body.meta.session_id).trim();
        appendFitMateStyleResult(body.data);
        setChatStatus(body?.meta?.source === "fallback" ? "Fallback image review loaded." : "Style review complete.", body?.meta?.source === "fallback" ? "error" : "ok");
    } catch (error) {
        appendFitMateMessage("assistant", "Image review is temporarily unavailable. Please try again after checking your upload or result URL.");
        setChatStatus(`Style review failed: ${error.message || error}`, "error");
    } finally {
        setFitMateLoading(false);
    }
}
function renderFitMateWorkspaceContext() {
    if (!isFitMatePage()) return;
    const snapshot = getFitMateContextSnapshot();
    const sourceBadge = $("fitmateSourceBadge");
    const sourceLink = $("fitmateReturnLink");
    const productCard = $("fitmateContextProduct");
    const productImage = $("fitmateContextProductImage");
    const productName = $("fitmateContextProductName");
    const productSummary = $("fitmateContextProductSummary");
    const productCode = $("fitmateContextProductCode");
    const analysisBlock = $("fitmateContextAnalysis");
    const bodyShape = $("fitmateContextBody");
    const faceShape = $("fitmateContextFace");
    const emotion = $("fitmateContextEmotion");
    const promptText = $("fitmateContextPrompt");
    const catalogMeta = $("fitmateContextCatalog");
    const sessionText = $("fitmateContextSession");

    if (sourceBadge) sourceBadge.textContent = snapshot?.source_label || "Workspace";
    if (sourceLink) {
        const href = String(snapshot?.source_url || "index.html").trim() || "index.html";
        sourceLink.href = href;
        sourceLink.textContent = snapshot?.source_label ? `Return to ${snapshot.source_label}` : "Return to previous page";
    }

    const product = snapshot?.selected_product || null;
    if (productCard) productCard.hidden = !product;
    if (product) {
        if (productImage) productImage.src = product.thumbnail_url || product.reference_image_url || "";
        if (productName) productName.textContent = product.name || "-";
        if (productSummary) productSummary.textContent = product.summary || "-";
        if (productCode) productCode.textContent = product.code || "-";
    }

    const studio = snapshot?.studio || null;
    const hasStudioContext = !!(studio && (studio.body_shape || studio.face_shape || studio.emotion || studio.manual_prompt));
    if (analysisBlock) analysisBlock.hidden = !hasStudioContext;
    if (bodyShape) bodyShape.textContent = studio?.body_shape || "-";
    if (faceShape) faceShape.textContent = studio?.face_shape || "-";
    if (emotion) emotion.textContent = studio?.emotion || "-";
    if (promptText) promptText.textContent = studio?.manual_prompt || "-";

    if (catalogMeta) {
        const category = String(snapshot?.catalog?.current_category || "all").toUpperCase();
        const query = String(snapshot?.catalog?.current_query || "").trim();
        catalogMeta.textContent = query ? `${category} | ${query}` : category;
    }
    if (sessionText) sessionText.textContent = ensureFitMateSessionId();
    renderFitMateStylePanel();
}
function bindFitMatePageChrome() {
    if (!isFitMatePage()) return;
    const reset = $("fitmateResetButton");
    const askButton = $("fitmateAskProductButton");
    const recommendButton = $("fitmateRecommendButton");
    const uploadButton = $("fitmateStyleUploadButton");
    const styleFile = $("fitmateStyleFile");
    const useContextButton = $("fitmateStyleUseContextButton");
    const clearStyleButton = $("fitmateStyleClearButton");

    if (reset && !reset.dataset.bound) {
        reset.dataset.bound = "1";
        reset.addEventListener("click", () => resetFitMateConversation());
    }
    if (askButton && !askButton.dataset.bound) {
        askButton.dataset.bound = "1";
        askButton.addEventListener("click", () => {
            const product = getCurrentFitMateProduct();
            if (!product?.name) return;
            const input = $("chatTextInput");
            if (input) input.value = `${product.name}에 대해 설명해줘`;
            input?.focus();
        });
    }
    if (recommendButton && !recommendButton.dataset.bound) {
        recommendButton.dataset.bound = "1";
        recommendButton.addEventListener("click", () => {
            void requestFitMateRecommendations("outfit", "Workspace Recommendations");
        });
    }
    if (uploadButton && styleFile && !uploadButton.dataset.bound) {
        uploadButton.dataset.bound = "1";
        uploadButton.addEventListener("click", () => styleFile.click());
    }
    if (styleFile && !styleFile.dataset.bound) {
        styleFile.dataset.bound = "1";
        styleFile.addEventListener("change", async () => {
            const file = styleFile.files?.[0];
            if (!file) return;
            try {
                setChatStatus("Uploading image for review...");
                await uploadFitMateStyleImage(file);
                setChatStatus("Image ready for review.", "ok");
            } catch (error) {
                setChatStatus(`Upload failed: ${error.message || error}`, "error");
            } finally {
                styleFile.value = "";
            }
        });
    }
    if (useContextButton && !useContextButton.dataset.bound) {
        useContextButton.dataset.bound = "1";
        useContextButton.addEventListener("click", () => {
            const selected = selectFitMateReusableImage();
            if (!selected) {
                setChatStatus("No reusable image is available from the current page yet.", "error");
                return;
            }
            setChatStatus(`${selected.label} selected for review.`, "ok");
        });
    }
    if (clearStyleButton && !clearStyleButton.dataset.bound) {
        clearStyleButton.dataset.bound = "1";
        clearStyleButton.addEventListener("click", () => {
            clearFitMateStyleSelection();
            setChatStatus("Selected review image cleared.", "ok");
        });
    }
    document.querySelectorAll("[data-fitmate-style-action]").forEach((button) => {
        if (button.dataset.bound) return;
        button.dataset.bound = "1";
        button.addEventListener("click", () => {
            const action = String(button.getAttribute("data-fitmate-style-action") || "").trim();
            if (action === "tpo") {
                void sendFitMateStyleReview("이 룩이 어떤 TPO에 가장 잘 맞는지 한국어로 설명해줘.");
                return;
            }
            if (action === "minimal-change") {
                void sendFitMateStyleReview("이 룩을 한국어로 리뷰하고 우리 상품 중 최소 수정으로 가장 효과적인 아이템 1개를 추천해줘.");
            }
        });
    });
    ensureFitMateStyleSelection();
    renderFitMateStylePanel();
}
function bindCatalogFitMate() {
    const sendButton = $("chatSendButton");
    const textInput = $("chatTextInput");

    if (!sendButton || !textInput) return;

    if (sendButton && !sendButton.dataset.bound) {
        sendButton.dataset.bound = "1";
        sendButton.addEventListener("click", () => {
            const value = textInput?.value || "";
            void sendFitMateChatMessage(value);
            if (textInput) textInput.value = "";
        });
    }
    if (textInput && !textInput.dataset.bound) {
        textInput.dataset.bound = "1";
        textInput.addEventListener("keydown", (event) => {
            if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void sendFitMateChatMessage(textInput.value);
                textInput.value = "";
            }
        });
    }
    document.querySelectorAll("[data-fitmate-action]").forEach((button) => {
        if (button.dataset.bound) return;
        button.dataset.bound = "1";
        button.addEventListener("click", () => {
            const action = String(button.getAttribute("data-fitmate-action") || "");
            if (action === "recommend-body") {
                void requestFitMateRecommendations("single", "Body-Friendly Picks");
                return;
            }
            if (action === "recommend-outfit") {
                void requestFitMateRecommendations("outfit", "Similar Outfit Ideas");
            }
        });
    });
    if (!assistantState.history.length) {
        assistantState.history = [{ type: "message", role: "assistant", text: FITMATE_DEFAULT_GREETING }];
        saveFitMateHistory();
    }
    restoreFitMateHistory();
    applyFitMateWindowState();
    renderFitMateWorkspaceContext();
    setChatStatus(`${getFitMatePageName().charAt(0).toUpperCase()}${getFitMatePageName().slice(1)} assistant ready.`);
    ensureFitMateSessionId();
}
window.onclick = function(event) {
    if (event.target && event.target.classList && event.target.classList.contains("modal-overlay")) {
        event.target.style.display = "none";
    }
};
function toggleHeart(element) {
    if (!element) return;
    element.classList.toggle("active");
    element.textContent = element.classList.contains("active") ? "\u2665" : "\u2661";
}
function previewUpload(input) {
    if (!input?.files?.[0]) return;
    if (isDetailPage()) {
        handleDetailPhotoUpload({ target: input });
        return;
    }
    const reader = new FileReader();
    reader.onload = (event) => {
        const outputZone = $("outputZone");
        if (!outputZone) return;
        outputZone.innerHTML = `<img src="${event.target?.result || ""}" style="width:100%;height:100%;object-fit:contain;">`;
    };
    reader.readAsDataURL(input.files[0]);
}
function generateTryOn() {
    const targetCode = currentDetailProduct?.code;
    window.location.href = targetCode ? `studio.html?product=${encodeURIComponent(targetCode)}` : "studio.html";
}
function setDetailLoading(show, message = "Processing image...") {
    const indicator = $("loadingIndicator");
    if (!indicator) return;
    indicator.hidden = !show;
    const text = $("loadingText");
    if (text) text.textContent = String(message || "Processing image...");
}
function setDetailResultButtonsVisible(show) {
    if ($("saveBtn")) $("saveBtn").hidden = !show;
    if ($("shareBtn")) $("shareBtn").hidden = !show;
}
function setDetailGenerateEnabled(enabled) {
    const button = $("generateBtn");
    if (!button) return;
    button.disabled = !enabled;
}
function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}
function clampStepValue(value, limits) {
    const numeric = pickNumber(value, limits.min);
    const bounded = clamp(numeric, limits.min, limits.max);
    const snapped = limits.min + Math.round((bounded - limits.min) / limits.step) * limits.step;
    return clamp(snapped, limits.min, limits.max);
}
function wrapAngle(value) {
    const normalized = Number(value) % 360;
    return normalized < 0 ? normalized + 360 : normalized;
}
function toRadians(value) {
    return (Number(value) * Math.PI) / 180;
}
function distanceBetween(a, b) {
    return Math.hypot((a?.x || 0) - (b?.x || 0), (a?.y || 0) - (b?.y || 0));
}
function getNearestAzimuthAnchor(value) {
    return wrapAngle(Math.round(wrapAngle(value) / 45) * 45) % 360;
}
function getAzimuthDescriptor(value) {
    const normalized = getNearestAzimuthAnchor(value);
    const labels = {
        0: "Front View",
        45: "Front Right View",
        90: "Right View",
        135: "Back Right View",
        180: "Back View",
        225: "Back Left View",
        270: "Left View",
        315: "Front Left View",
    };
    return labels[normalized] || `${normalized}\u00b0`;
}
function getElevationDescriptor(value) {
    const normalized = clampStepValue(value, DETAIL_QWEN_LIMITS.elevation);
    if (normalized <= -15) return "Low Angle";
    if (normalized < 15) return "Eye Level";
    if (normalized < 45) return "Elevated View";
    return "High Angle";
}
function getElevationPromptDescriptor(value) {
    const normalized = clampStepValue(value, DETAIL_QWEN_LIMITS.elevation);
    if (normalized <= -15) return "low-angle shot";
    if (normalized < 15) return "eye-level shot";
    if (normalized < 45) return "elevated shot";
    return "high-angle shot";
}
function getDetailAzimuthValue() {
    return clampStepValue($("azimuthSlider")?.value, DETAIL_QWEN_LIMITS.azimuth);
}
function getDetailElevationValue() {
    return clampStepValue($("elevationSlider")?.value, DETAIL_QWEN_LIMITS.elevation);
}
function setDetailSliderValue(sliderId, value, limits) {
    const slider = $(sliderId);
    if (!slider) return;
    slider.value = String(clampStepValue(value, limits));
}
function buildDetailAnglePrompt(azimuth, elevation) {
    return `<sks> ${getAzimuthDescriptor(azimuth).toLowerCase()} ${getElevationPromptDescriptor(elevation)} medium shot`;
}
function getCirclePoint(cx, cy, radius, degrees) {
    const radians = toRadians(degrees);
    return {
        x: cx + radius * Math.cos(radians),
        y: cy + radius * Math.sin(radians),
    };
}
function getOrbitPoint(cx, cy, radiusX, radiusY, degrees) {
    const radians = toRadians(degrees);
    return {
        x: cx + radiusX * Math.sin(radians),
        y: cy + radiusY * Math.cos(radians),
    };
}
function getDetailCameraLayout() {
    const canvas = $("detailCameraCanvas");
    const width = Number(canvas?.width || 672);
    const height = Number(canvas?.height || 540);
    const orbitCenter = { x: width * 0.49, y: height * 0.66 };
    const orbitRadiusX = width * 0.31;
    const orbitRadiusY = height * 0.12;
    const elevationPivot = { x: width * 0.25, y: height * 0.46 };
    const elevationRadius = width * 0.15;
    const elevationStart = 130;
    const elevationEnd = 230;
    const subject = {
        x: orbitCenter.x,
        y: height * 0.46,
        w: width * 0.13,
        h: height * 0.21,
        tilt: 0,
    };
    return {
        width,
        height,
        orbitCenter,
        orbitRadiusX,
        orbitRadiusY,
        elevationPivot,
        elevationRadius,
        elevationStart,
        elevationEnd,
        subject,
    };
}
function getElevationAngleFromValue(value, layout = getDetailCameraLayout()) {
    const ratio = (clampStepValue(value, DETAIL_QWEN_LIMITS.elevation) - DETAIL_QWEN_LIMITS.elevation.min)
        / (DETAIL_QWEN_LIMITS.elevation.max - DETAIL_QWEN_LIMITS.elevation.min);
    return layout.elevationStart + (layout.elevationEnd - layout.elevationStart) * ratio;
}
function getElevationValueFromAngle(angle, layout = getDetailCameraLayout()) {
    const bounded = clamp(angle, layout.elevationStart, layout.elevationEnd);
    const ratio = (bounded - layout.elevationStart) / (layout.elevationEnd - layout.elevationStart);
    return clampStepValue(
        DETAIL_QWEN_LIMITS.elevation.min + ratio * (DETAIL_QWEN_LIMITS.elevation.max - DETAIL_QWEN_LIMITS.elevation.min),
        DETAIL_QWEN_LIMITS.elevation,
    );
}
function getDetailCameraTargets(azimuth = getDetailAzimuthValue(), elevation = getDetailElevationValue()) {
    const layout = getDetailCameraLayout();
    const azimuthHandle = getOrbitPoint(layout.orbitCenter.x, layout.orbitCenter.y, layout.orbitRadiusX, layout.orbitRadiusY, azimuth);
    const elevationHandle = getCirclePoint(
        layout.elevationPivot.x,
        layout.elevationPivot.y,
        layout.elevationRadius,
        getElevationAngleFromValue(elevation, layout),
    );
    return { layout, azimuthHandle, elevationHandle };
}
function drawRoundedRect(context, x, y, width, height, radius) {
    const r = Math.min(radius, width / 2, height / 2);
    context.beginPath();
    context.moveTo(x + r, y);
    context.arcTo(x + width, y, x + width, y + height, r);
    context.arcTo(x + width, y + height, x, y + height, r);
    context.arcTo(x, y + height, x, y, r);
    context.arcTo(x, y, x + width, y, r);
    context.closePath();
}
function drawDetailCameraGrid(context, layout) {
    const horizonY = layout.height * 0.39;
    const vanishingX = layout.width * 0.49;
    context.save();
    context.strokeStyle = "rgba(120, 170, 255, 0.08)";
    context.lineWidth = 1;
    for (let row = 0; row < 12; row += 1) {
        const t = row / 11;
        const y = horizonY + Math.pow(t, 1.5) * (layout.height * 0.44);
        const inset = t * layout.width * 0.12;
        context.beginPath();
        context.moveTo(inset, y);
        context.lineTo(layout.width - inset, y);
        context.stroke();
    }
    for (let col = -7; col <= 7; col += 1) {
        const startX = vanishingX + col * layout.width * 0.095;
        context.beginPath();
        context.moveTo(vanishingX, horizonY);
        context.lineTo(startX, layout.height * 0.88);
        context.stroke();
    }
    context.restore();
}
function drawDetailCameraSubject(context, layout) {
    const { subject } = layout;
    context.save();
    context.translate(subject.x, subject.y);
    context.rotate(subject.tilt);
    context.shadowColor = "rgba(0, 0, 0, 0.36)";
    context.shadowBlur = 24;
    context.shadowOffsetY = 14;
    context.fillStyle = "#34354f";
    drawRoundedRect(context, -subject.w / 2, -subject.h / 2, subject.w, subject.h, 8);
    context.fill();
    context.shadowColor = "transparent";
    context.save();
    drawRoundedRect(context, -subject.w / 2 + 4, -subject.h / 2 + 4, subject.w - 8, subject.h - 8, 6);
    context.clip();
    if (detailCameraState.previewImage && detailCameraState.previewImage.complete) {
        const img = detailCameraState.previewImage;
        const scale = Math.max((subject.w - 8) / img.width, (subject.h - 8) / img.height);
        const drawW = img.width * scale;
        const drawH = img.height * scale;
        context.drawImage(img, -drawW / 2, -drawH / 2, drawW, drawH);
    } else {
        context.fillStyle = "#2d2f45";
        context.fillRect(-subject.w / 2 + 4, -subject.h / 2 + 4, subject.w - 8, subject.h - 8);
        context.fillStyle = "#ffd29a";
        context.beginPath();
        context.arc(0, -10, 28, 0, Math.PI * 2);
        context.fill();
        context.fillStyle = "#2f2f2f";
        context.beginPath();
        context.arc(-8, -15, 3, 0, Math.PI * 2);
        context.arc(8, -15, 3, 0, Math.PI * 2);
        context.fill();
        context.strokeStyle = "#7c5936";
        context.lineWidth = 2.5;
        context.beginPath();
        context.arc(0, -6, 11, 0.3, Math.PI - 0.3);
        context.stroke();
    }
    context.restore();
    context.restore();
}
function drawDetailCameraBody(context, fromPoint, toPoint) {
    const angle = Math.atan2(toPoint.y - fromPoint.y, toPoint.x - fromPoint.x);
    context.save();
    context.translate(fromPoint.x, fromPoint.y);
    context.rotate(angle);
    context.shadowColor = "rgba(0, 0, 0, 0.25)";
    context.shadowBlur = 12;
    context.shadowOffsetY = 4;
    context.fillStyle = "#35506d";
    context.beginPath();
    context.moveTo(-36, -8);
    context.lineTo(-12, -8);
    context.lineTo(-12, 10);
    context.lineTo(-36, 18);
    context.closePath();
    context.fill();
    context.fillStyle = "#30475f";
    drawRoundedRect(context, -12, -14, 34, 28, 6);
    context.fill();
    context.fillStyle = "#ffd600";
    context.beginPath();
    context.arc(28, 0, 14, 0, Math.PI * 2);
    context.fill();
    context.restore();
}
function drawDetailCameraHandle(context, point, fill, halo, radius) {
    context.save();
    context.shadowColor = halo;
    context.shadowBlur = 16;
    context.fillStyle = fill;
    context.beginPath();
    context.arc(point.x, point.y, radius, 0, Math.PI * 2);
    context.fill();
    context.restore();
}
function drawDetailCameraCanvas() {
    const canvas = $("detailCameraCanvas");
    if (!canvas) return;
    const context = canvas.getContext("2d");
    if (!context) return;
    const layout = getDetailCameraLayout();
    detailCameraState.lastCanvasSize = `${layout.width}x${layout.height}`;
    const { azimuthHandle, elevationHandle } = getDetailCameraTargets();
    const subjectTarget = { x: layout.subject.x, y: layout.subject.y - 2 };
    const elevationTarget = {
        x: layout.subject.x - (layout.subject.w * 0.48),
        y: layout.subject.y + 4,
    };

    context.clearRect(0, 0, layout.width, layout.height);
    drawDetailCameraGrid(context, layout);

    context.save();
    context.strokeStyle = "#16ffd0";
    context.lineWidth = 8;
    context.beginPath();
    context.ellipse(layout.orbitCenter.x, layout.orbitCenter.y, layout.orbitRadiusX, layout.orbitRadiusY, 0, 0, Math.PI * 2);
    context.stroke();
    context.restore();

    context.save();
    context.strokeStyle = "#ff75d0";
    context.lineWidth = 8;
    context.lineCap = "round";
    context.beginPath();
    context.arc(
        layout.elevationPivot.x,
        layout.elevationPivot.y,
        layout.elevationRadius,
        toRadians(layout.elevationStart),
        toRadians(layout.elevationEnd),
    );
    context.stroke();
    context.restore();

    drawDetailCameraSubject(context, layout);

    context.save();
    context.strokeStyle = "rgba(255, 117, 208, 0.54)";
    context.lineWidth = 2.5;
    context.beginPath();
    context.moveTo(elevationHandle.x, elevationHandle.y);
    context.lineTo(elevationTarget.x, elevationTarget.y);
    context.stroke();
    context.restore();

    context.save();
    context.strokeStyle = "#ffae1a";
    context.lineWidth = 2;
    context.beginPath();
    context.moveTo(azimuthHandle.x, azimuthHandle.y);
    context.lineTo(subjectTarget.x, subjectTarget.y);
    context.stroke();
    context.restore();

    drawDetailCameraBody(context, azimuthHandle, subjectTarget);
    drawDetailCameraHandle(context, azimuthHandle, "#16ffd0", "rgba(22, 255, 208, 0.65)", 18);
    drawDetailCameraHandle(context, elevationHandle, "#ff75d0", "rgba(255, 117, 208, 0.56)", 16);
}
function scheduleDetailCameraRedraw() {
    if (!isDetailPage()) return;
    window.requestAnimationFrame(() => drawDetailCameraCanvas());
}
function updateDetailCameraVisual() {
    scheduleDetailCameraRedraw();
}
function setDetailCameraTexture(src) {
    const normalized = String(src || "").trim();
    detailCameraState.previewImageSrc = normalized;
    detailCameraState.previewImage = null;
    if (!normalized) {
        scheduleDetailCameraRedraw();
        return;
    }
    const image = new Image();
    image.crossOrigin = "anonymous";
    image.onload = () => {
        if (detailCameraState.previewImageSrc !== normalized) return;
        detailCameraState.previewImage = image;
        scheduleDetailCameraRedraw();
    };
    image.onerror = () => {
        if (detailCameraState.previewImageSrc !== normalized) return;
        detailCameraState.previewImage = null;
        scheduleDetailCameraRedraw();
    };
    image.src = normalized;
}
function getDetailCanvasPoint(event) {
    const canvas = $("detailCameraCanvas");
    const rect = canvas?.getBoundingClientRect();
    if (!canvas || !rect) return { x: 0, y: 0 };
    return {
        x: ((event.clientX - rect.left) / rect.width) * canvas.width,
        y: ((event.clientY - rect.top) / rect.height) * canvas.height,
    };
}
function updateDetailAzimuthFromPoint(point) {
    const { layout } = getDetailCameraTargets();
    const dx = (point.x - layout.orbitCenter.x) / layout.orbitRadiusX;
    const dy = (point.y - layout.orbitCenter.y) / layout.orbitRadiusY;
    const radians = Math.atan2(dx, dy);
    const rawDegrees = wrapAngle((radians * 180) / Math.PI);
    setDetailSliderValue("azimuthSlider", rawDegrees, DETAIL_QWEN_LIMITS.azimuth);
    syncDetailAngleUi();
}
function updateDetailElevationFromPoint(point) {
    const { layout } = getDetailCameraTargets();
    const rawAngle = (Math.atan2(point.y - layout.elevationPivot.y, point.x - layout.elevationPivot.x) * 180) / Math.PI;
    let normalized = rawAngle;
    if (normalized < layout.elevationStart) normalized += 360;
    const elevation = getElevationValueFromAngle(normalized, layout);
    setDetailSliderValue("elevationSlider", elevation, DETAIL_QWEN_LIMITS.elevation);
    syncDetailAngleUi();
}
function handleDetailCameraPointerDown(event) {
    const canvas = $("detailCameraCanvas");
    if (!canvas) return;
    const point = getDetailCanvasPoint(event);
    const { azimuthHandle, elevationHandle } = getDetailCameraTargets();
    const azimuthDistance = distanceBetween(point, azimuthHandle);
    const elevationDistance = distanceBetween(point, elevationHandle);
    if (azimuthDistance > 28 && elevationDistance > 28) return;
    detailCameraState.dragMode = azimuthDistance <= elevationDistance ? "azimuth" : "elevation";
    detailCameraState.pointerId = event.pointerId;
    canvas.classList.add("is-dragging");
    canvas.setPointerCapture(event.pointerId);
    if (detailCameraState.dragMode === "azimuth") updateDetailAzimuthFromPoint(point);
    if (detailCameraState.dragMode === "elevation") updateDetailElevationFromPoint(point);
}
function handleDetailCameraPointerMove(event) {
    if (!detailCameraState.dragMode || detailCameraState.pointerId !== event.pointerId) return;
    const point = getDetailCanvasPoint(event);
    if (detailCameraState.dragMode === "azimuth") updateDetailAzimuthFromPoint(point);
    if (detailCameraState.dragMode === "elevation") updateDetailElevationFromPoint(point);
}
function handleDetailCameraPointerUp(event) {
    const canvas = $("detailCameraCanvas");
    if (canvas && detailCameraState.pointerId === event.pointerId) {
        canvas.classList.remove("is-dragging");
        try {
            canvas.releasePointerCapture(event.pointerId);
        } catch (_) {
            // ignore
        }
    }
    if (detailCameraState.pointerId === event.pointerId) {
        detailCameraState.dragMode = "";
        detailCameraState.pointerId = null;
    }
}
function bindDetailCameraCanvas() {
    const canvas = $("detailCameraCanvas");
    if (!canvas || canvas.dataset.bound === "true") return;
    canvas.dataset.bound = "true";
    canvas.addEventListener("pointerdown", handleDetailCameraPointerDown);
    canvas.addEventListener("pointermove", handleDetailCameraPointerMove);
    canvas.addEventListener("pointerup", handleDetailCameraPointerUp);
    canvas.addEventListener("pointercancel", handleDetailCameraPointerUp);
    canvas.addEventListener("lostpointercapture", () => {
        canvas.classList.remove("is-dragging");
        detailCameraState.dragMode = "";
        detailCameraState.pointerId = null;
    });
    window.addEventListener("resize", scheduleDetailCameraRedraw);
}
function syncDetailAngleUi() {
    const azimuth = getDetailAzimuthValue();
    const elevation = getDetailElevationValue();
    setDetailSliderValue("azimuthSlider", azimuth, DETAIL_QWEN_LIMITS.azimuth);
    setDetailSliderValue("elevationSlider", elevation, DETAIL_QWEN_LIMITS.elevation);
    updateAzimuthValue(azimuth);
    updateElevationValue(elevation);
    updateDetailCameraVisual();
    const summary = $("cameraSummary");
    if (summary) summary.textContent = `Azimuth ${azimuth}\u00b0 | Elevation ${elevation}\u00b0`;
    const prompt = $("detailAnglePrompt");
    if (prompt) prompt.textContent = buildDetailAnglePrompt(azimuth, elevation);
    document.querySelectorAll("[data-azimuth-preset]").forEach((button) => {
        const active = Number(button.getAttribute("data-azimuth-preset")) === azimuth;
        button.classList.toggle("is-active", active);
    });
    document.querySelectorAll("[data-elevation-preset]").forEach((button) => {
        const active = Number(button.getAttribute("data-elevation-preset")) === elevation;
        button.classList.toggle("is-active", active);
    });
}
function renderDetailOutput(imageSrc, altText = "AI try-on result", noteText = "") {
    const outputZone = $("outputZone");
    if (!outputZone) return;
    const src = String(imageSrc || "").trim();
    if (!src) {
        outputZone.innerHTML = `<p class="upload-zone-copy">Your virtual fit will appear here</p>`;
        return;
    }
    const noteMarkup = String(noteText || "").trim()
        ? `<p class="detail-output-note">${escapeHtml(noteText)}</p>`
        : "";
    outputZone.innerHTML = `
        <div class="detail-output-frame">
            <img src="${escapeHtml(src)}" class="detail-output-image" alt="${escapeHtml(altText)}">
            ${noteMarkup}
        </div>
    `;
}
function updateAzimuthValue(value) {
    const normalized = clampStepValue(value, DETAIL_QWEN_LIMITS.azimuth);
    if ($("azimuthValue")) $("azimuthValue").textContent = `${normalized}\u00b0 | ${getAzimuthDescriptor(normalized)}`;
}
function updateElevationValue(value) {
    const normalized = clampStepValue(value, DETAIL_QWEN_LIMITS.elevation);
    if ($("elevationValue")) $("elevationValue").textContent = `${normalized}\u00b0 | ${getElevationDescriptor(normalized)}`;
}
function resetDetailTryOnState() {
    detailTryOnState.uploadedFile = null;
    detailTryOnState.segmentationFilename = "";
    detailTryOnState.step2ResultFile = "";
    detailTryOnState.selectedBackground = "";
    detailTryOnState.originalImageDimensions = null;
    detailTryOnState.finalImageSrc = "";
    detailTryOnState.finalOutputUrl = "";
    setDetailCameraTexture("");
    renderDetailOutput("");
    const section = $("backgroundSection");
    if (section) section.hidden = true;
    const grid = $("backgroundGrid");
    if (grid) grid.innerHTML = "";
    setDetailLoading(false);
    setDetailResultButtonsVisible(false);
    setDetailGenerateEnabled(false);
}
function bindDetailTryOnControls() {
    const azimuth = $("azimuthSlider");
    const elevation = $("elevationSlider");
    bindDetailCameraCanvas();
    if (azimuth) {
        azimuth.min = String(DETAIL_QWEN_LIMITS.azimuth.min);
        azimuth.max = String(DETAIL_QWEN_LIMITS.azimuth.max);
        azimuth.step = String(DETAIL_QWEN_LIMITS.azimuth.step);
        azimuth.addEventListener("input", () => syncDetailAngleUi());
    }
    if (elevation) {
        elevation.min = String(DETAIL_QWEN_LIMITS.elevation.min);
        elevation.max = String(DETAIL_QWEN_LIMITS.elevation.max);
        elevation.step = String(DETAIL_QWEN_LIMITS.elevation.step);
        elevation.addEventListener("input", () => syncDetailAngleUi());
    }
    document.querySelectorAll("[data-azimuth-preset]").forEach((button) => {
        button.addEventListener("click", () => {
            setDetailSliderValue("azimuthSlider", button.getAttribute("data-azimuth-preset"), DETAIL_QWEN_LIMITS.azimuth);
            syncDetailAngleUi();
        });
    });
    document.querySelectorAll("[data-elevation-preset]").forEach((button) => {
        button.addEventListener("click", () => {
            setDetailSliderValue("elevationSlider", button.getAttribute("data-elevation-preset"), DETAIL_QWEN_LIMITS.elevation);
            syncDetailAngleUi();
        });
    });
    syncDetailAngleUi();
}
function renderDetailBackgrounds(items) {
    const section = $("backgroundSection");
    const grid = $("backgroundGrid");
    if (!section || !grid) return;
    const backgrounds = Array.isArray(items) ? items : [];
    if (!backgrounds.length) {
        section.hidden = true;
        grid.innerHTML = "";
        detailTryOnState.selectedBackground = "";
        return;
    }
    section.hidden = false;
    grid.innerHTML = backgrounds.map((item, index) => `
        <button type="button" class="detail-background-card${index === 0 ? " is-active" : ""}" data-bg-filename="${escapeHtml(item.filename)}">
            <img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.filename)}">
        </button>
    `).join("");
    detailTryOnState.selectedBackground = backgrounds[0].filename || "";
    grid.querySelectorAll("[data-bg-filename]").forEach((button) => {
        button.addEventListener("click", () => {
            detailTryOnState.selectedBackground = String(button.getAttribute("data-bg-filename") || "").trim();
            grid.querySelectorAll("[data-bg-filename]").forEach((el) => el.classList.toggle("is-active", el === button));
        });
    });
}
async function loadDetailBackgrounds() {
    if (!isDetailPage()) return;
    try {
        const response = await fetch(apiUrl("decart", "/v1/photo/backgrounds?limit=18"), { method: "GET" });
        const body = await response.json().catch(() => ({}));
        if (!response.ok || !body?.success) throw new Error(body?.message || `HTTP ${response.status}`);
        renderDetailBackgrounds(Array.isArray(body.backgrounds) ? body.backgrounds : []);
    } catch (error) {
        renderDetailBackgrounds([]);
        const outputZone = $("outputZone");
        if (outputZone && !detailTryOnState.uploadedFile) {
            outputZone.innerHTML = `<p class="upload-zone-copy">${escapeHtml(`Background load failed: ${error.message || error}`)}</p>`;
        }
    }
}
function handleDetailPhotoUpload(event) {
    const file = event?.target?.files?.[0];
    if (!file) return;
    detailTryOnState.uploadedFile = file;
    detailTryOnState.segmentationFilename = "";
    detailTryOnState.step2ResultFile = "";
    detailTryOnState.finalImageSrc = "";
    detailTryOnState.finalOutputUrl = "";
    setDetailResultButtonsVisible(false);

    const reader = new FileReader();
    reader.onload = (loadEvent) => {
        const previewSrc = String(loadEvent.target?.result || "");
        setDetailCameraTexture(previewSrc);
        renderDetailOutput(previewSrc, "Uploaded preview");

        const image = new Image();
        image.onload = async () => {
            detailTryOnState.originalImageDimensions = { width: image.width, height: image.height };
            setDetailGenerateEnabled(true);
            await loadDetailBackgrounds();
        };
        image.src = previewSrc;
    };
    reader.readAsDataURL(file);
}
async function runDetailSegmentStep() {
    if (!detailTryOnState.uploadedFile) throw new Error("Please upload a photo first.");
    setDetailLoading(true, "Step 1: Segmenting person...");
    const formData = new FormData();
    formData.append("photo", detailTryOnState.uploadedFile);
    const response = await fetch(apiUrl("decart", "/v1/photo/segment"), { method: "POST", body: formData });
    const body = await response.json().catch(() => ({}));
    if (!response.ok || !body?.success) throw new Error(body?.message || `HTTP ${response.status}`);
    detailTryOnState.segmentationFilename = String(body.seg_filename || "").trim();
    detailTryOnState.originalImageDimensions = {
        width: Number(body.original_width) || detailTryOnState.originalImageDimensions?.width || 0,
        height: Number(body.original_height) || detailTryOnState.originalImageDimensions?.height || 0,
    };
}
async function runDetailFitStep() {
    if (!detailTryOnState.segmentationFilename) throw new Error("Segmentation result is missing.");
    if (!detailTryOnState.selectedBackground) throw new Error("Please choose a background.");
    if (!detailTryOnState.originalImageDimensions?.width || !detailTryOnState.originalImageDimensions?.height) {
        throw new Error("Original image dimensions are missing.");
    }
    const garmentImageUrl = String($("productImageUrl")?.value || currentDetailProduct?.reference_image_url || "").trim();
    if (!garmentImageUrl) throw new Error("Product garment image is missing.");
    setDetailLoading(true, "Step 2: Applying virtual fitting...");
    const response = await fetch(apiUrl("decart", "/v1/photo/fit"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            seg_filename: detailTryOnState.segmentationFilename,
            garment_image_url: garmentImageUrl,
            product_code: currentDetailProduct?.code || "",
            background_filename: detailTryOnState.selectedBackground,
            original_width: detailTryOnState.originalImageDimensions?.width || 0,
            original_height: detailTryOnState.originalImageDimensions?.height || 0,
            session_id: getTelemetryEventSessionId(),
            anonymous_id: getTelemetryAnonymousId(),
            locale: String(navigator.language || "ko-KR").trim(),
            language: String(String(navigator.language || "").split("-")[0] || "unknown").trim().toLowerCase(),
        }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok || !body?.success) throw new Error(body?.message || `HTTP ${response.status}`);
    detailTryOnState.step2ResultFile = String(body.result_file || "").trim();
    detailTryOnState.finalOutputUrl = String(body.result_url || "").trim();
    detailTryOnState.finalImageSrc = detailTryOnState.finalOutputUrl;
    renderDetailOutput(detailTryOnState.finalOutputUrl, "Virtual fitting result");
    refreshFitMateContextFromCurrentPage();
}
async function runDetailQwenStep() {
    if (!detailTryOnState.step2ResultFile) throw new Error("Fitting result is missing.");
    const azimuth = getDetailAzimuthValue();
    const elevation = getDetailElevationValue();
    setDetailLoading(true, "Step 3: Generating Qwen view...");
    const response = await fetch(apiUrl("decart", "/v1/photo/qwen"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            result_file: detailTryOnState.step2ResultFile,
            azimuth,
            elevation,
            session_id: getTelemetryEventSessionId(),
            product_code: currentDetailProduct?.code || "",
            anonymous_id: getTelemetryAnonymousId(),
            locale: String(navigator.language || "ko-KR").trim(),
            language: String(String(navigator.language || "").split("-")[0] || "unknown").trim().toLowerCase(),
        }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok || !body?.success) throw new Error(body?.message || `HTTP ${response.status}`);
    detailTryOnState.finalImageSrc = String(body.image || "").trim();
    detailTryOnState.finalOutputUrl = String(body.output_url || detailTryOnState.finalOutputUrl || "").trim();
    renderDetailOutput(detailTryOnState.finalImageSrc, "AI try-on result");
    refreshFitMateContextFromCurrentPage();
}
async function runDetailTryOnPipeline() {
    if (!isDetailPage()) return;
    if (!detailTryOnState.uploadedFile) {
        window.alert("Please upload a photo first.");
        return;
    }
    if (!detailTryOnState.selectedBackground) {
        window.alert("Please choose a background.");
        return;
    }
    const button = $("generateBtn");
    if (button) button.disabled = true;
    try {
        await runDetailSegmentStep();
        await runDetailFitStep();
        try {
            await runDetailQwenStep();
        } catch (qwenError) {
            const qwenMessage = String(qwenError?.message || qwenError || "").trim();
            const fallbackSummary = /timed out/i.test(qwenMessage)
                ? "Qwen view generation timed out. Showing the fitted image instead."
                : "Qwen view generation failed. Showing the fitted image instead.";
            const fallbackNote = qwenMessage
                ? `${fallbackSummary} Error: ${qwenMessage}`
                : fallbackSummary;
            console.error("Qwen step failed:", qwenError);
            renderDetailOutput(detailTryOnState.finalOutputUrl, "Virtual fitting result", fallbackNote);
            detailTryOnState.finalImageSrc = detailTryOnState.finalOutputUrl;
        }
        setDetailResultButtonsVisible(true);
    } catch (error) {
        const outputZone = $("outputZone");
        if (outputZone) outputZone.innerHTML = `<p class="upload-zone-copy">${escapeHtml(`AI virtual try-on failed: ${error.message || error}`)}</p>`;
    } finally {
        setDetailLoading(false);
        if (button) button.disabled = false;
    }
}
async function saveDetailResult() {
    const image = $("outputZone")?.querySelector("img") || $("detailMainImg");
    const src = String(image?.src || "").trim();
    if (!src) return;
    try {
        const response = await fetch(src);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        const fileBase = currentDetailProduct?.code || "fitting-space";
        link.href = url;
        link.download = `${fileBase}.jpg`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
    } catch (_) {
        window.open(src, "_blank", "noopener");
    }
}
async function shareDetailProduct() {
    const shareUrl = detailTryOnState.finalOutputUrl
        ? new URL(detailTryOnState.finalOutputUrl, window.location.origin).toString()
        : window.location.href;
    try {
        if (navigator.share) {
            await navigator.share({ title: currentDetailProduct?.name || "Fitting Space", url: shareUrl });
            return;
        }
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(shareUrl);
            return;
        }
    } catch (_) {
        // fall through
    }
    window.prompt("Copy this link:", shareUrl);
}
function setStudioStatus(message, level = "info") {
    const status = $("rtStatus");
    if (!status) return;
    status.textContent = String(message || "");
    if (level === "ok") {
        status.style.color = "#1b7f3a";
        status.style.borderColor = "#1b7f3a";
    } else if (level === "error") {
        status.style.color = "#b62828";
        status.style.borderColor = "#b62828";
    } else {
        status.style.color = "#1a1a1a";
        status.style.borderColor = "#000";
    }
}
function wait(ms) { return new Promise((resolve) => setTimeout(resolve, ms)); }
async function waitForVideoReady(videoElement, timeoutMs = 2500) {
    const started = Date.now();
    while (Date.now() - started < timeoutMs) {
        if (videoElement?.videoWidth > 0 && videoElement?.videoHeight > 0) return;
        await wait(80);
    }
}
function updateStudioMeta() {
    const meta = $("rtMeta");
    if (!meta) return;
    const track = studioState.stream?.getVideoTracks?.()[0];
    const setting = track ? track.getSettings() : {};
    meta.textContent = `session=${studioState.sessionId || "-"} | decart=${studioState.decartMode} | camera=${setting.width || "-"}x${setting.height || "-"}@${setting.frameRate || "-"}fps`;
}
function updateAnalysisSummary(payload) {
    const latest = payload?.latest || payload;
    if (!latest) return;
    if ($("bodyTop1")) $("bodyTop1").textContent = latest?.body_shape?.top1 || "-";
    if ($("faceTop1")) $("faceTop1").textContent = latest?.face_shape?.top1 || "-";
    if ($("emotionTop1")) $("emotionTop1").textContent = latest?.emotion?.top1 || "-";
    if ($("analysisJson")) $("analysisJson").textContent = JSON.stringify(latest, null, 2);
    refreshFitMateContextFromCurrentPage();
}
function setDecartOutputLoading(show, message = "DECART CONNECTING...") {
    const loading = $("decartOutputLoading");
    if (!loading) return;
    loading.classList.toggle("show", !!show);
    const text = $("decartOutputLoadingText");
    if (text) text.textContent = String(message || "DECART CONNECTING...");
}
function setProductCodeStatus(message, level = "info") {
    const status = $("productCodeStatus");
    if (!status) return;
    status.textContent = String(message || "");
    status.style.color = level === "error" ? "#b62828" : (level === "ok" ? "#1b7f3a" : "#555");
}
function setCaptureGalleryMeta(message) {
    const meta = $("captureGalleryMeta");
    if (!meta) return;
    meta.textContent = String(message || "");
}
function sanitizeReferenceImageUrl(url) {
    const value = String(url || "").trim();
    if (!value) return "";
    if (/^https?:\/\//i.test(value)) return value;
    if (!value.startsWith("/")) return "";
    try {
        return new URL(value, window.location.origin).toString();
    } catch (_) {
        return "";
    }
}
function isPubliclyReachableHttpUrl(url) {
    try {
        const parsed = new URL(String(url || "").trim());
        const host = parsed.hostname.toLowerCase();
        if (!(parsed.protocol === "http:" || parsed.protocol === "https:")) return false;
        if (host === "localhost" || host === "127.0.0.1" || host === "0.0.0.0" || host.endsWith(".local")) return false;
        return true;
    } catch (_) {
        return false;
    }
}
function getSelectedProductCardImages(product) {
    const reference = String(product?.reference_image_url || "").trim();
    const candidates = [
        String(product?.thumbnail_url || "").trim(),
        ...(Array.isArray(product?.look_images) ? product.look_images : []).map((item) => String(item || "").trim()),
        ...(Array.isArray(product?.all_images) ? product.all_images : []).map((item) => String(item || "").trim()),
        ...(Array.isArray(product?.product_images) ? product.product_images : []).map((item) => String(item || "").trim()),
    ].filter(Boolean);

    let preview = candidates.find((url) => url && url !== reference) || candidates[0] || reference || "";
    if (!preview) preview = reference;
    return {
        preview,
        reference: reference || preview || "",
    };
}
function renderSelectedProductCard(product) {
    const card = $("selectedProductCard");
    if (!card) return;
    if (!product) {
        if ($("selectedProductImage")) $("selectedProductImage").removeAttribute("src");
        if ($("selectedProductReferenceImage")) $("selectedProductReferenceImage").removeAttribute("src");
        if ($("selectedProductName")) $("selectedProductName").textContent = "";
        if ($("selectedProductCodeLabel")) $("selectedProductCodeLabel").textContent = "";
        if ($("selectedProductSummary")) $("selectedProductSummary").textContent = "";
        card.hidden = true;
        refreshFitMateContextFromCurrentPage();
        return;
    }
    const media = getSelectedProductCardImages(product);
    if ($("selectedProductImage")) $("selectedProductImage").src = media.preview;
    if ($("selectedProductReferenceImage")) $("selectedProductReferenceImage").src = media.reference;
    if ($("selectedProductName")) $("selectedProductName").textContent = product.name || "-";
    if ($("selectedProductCodeLabel")) $("selectedProductCodeLabel").textContent = product.code || "-";
    if ($("selectedProductSummary")) $("selectedProductSummary").textContent = product.summary || product.prompt || "-";
    card.hidden = false;
    refreshFitMateContextFromCurrentPage();
}
function formatCaptureDate(value) {
    if (!value) return "-";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "-";
    return date.toLocaleString();
}
function formatCaptureSize(bytes) {
    const size = Number(bytes);
    if (!Number.isFinite(size) || size <= 0) return "-";
    if (size >= 1024 * 1024) return `${(size / (1024 * 1024)).toFixed(1)} MB`;
    if (size >= 1024) return `${Math.round(size / 1024)} KB`;
    return `${size} B`;
}
function renderCaptureGallery(items) {
    const grid = $("captureGalleryGrid");
    const empty = $("captureGalleryEmpty");
    if (!grid) return;
    const list = Array.isArray(items) ? items : [];
    studioState.captureItems = list;
    refreshFitMateContextFromCurrentPage();
    if (!list.length) {
        grid.innerHTML = "";
        if (empty) empty.hidden = false;
        setCaptureGalleryMeta("No captures saved yet.");
        return;
    }
    if (empty) empty.hidden = true;
    setCaptureGalleryMeta(`${list.length} captures from blob storage.`);
    grid.innerHTML = list.map((item) => `
        <article class="capture-gallery-card">
            <img class="capture-gallery-image" src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.filename || "capture")}">
            <div class="capture-gallery-info">
                <p class="capture-gallery-title">${escapeHtml(item.filename || "capture")}</p>
                <p class="capture-gallery-time">${escapeHtml(formatCaptureDate(item.captured_at))}</p>
                <p class="capture-gallery-size">${escapeHtml(formatCaptureSize(item.size))}</p>
            </div>
        </article>
    `).join("");
}
async function loadCaptureGallery() {
    if (!isStudioPage()) return;
    const grid = $("captureGalleryGrid");
    if (!grid) return;
    try {
        setCaptureGalleryMeta("Loading captures...");
        const response = await fetch(apiUrl("decart", "/v1/captures?limit=24"), { method: "GET" });
        if (!response.ok) throw new Error(`Capture gallery failed: HTTP ${response.status}`);
        const body = await response.json();
        renderCaptureGallery(Array.isArray(body?.items) ? body.items : []);
    } catch (error) {
        renderCaptureGallery([]);
        setCaptureGalleryMeta(`Capture gallery unavailable: ${error.message || error}`);
    }
}
function getManualPromptText() {
    return String($("rtPrompt")?.value || "").trim();
}
function setCaptureTimerButton(secondsRemaining = 0, active = false) {
    const button = $("captureTimerButton");
    if (!button) return;
    if (active) {
        button.textContent = `${Math.max(0, Math.ceil(secondsRemaining))}S`;
        button.classList.add("is-active");
        button.title = "Click to cancel scheduled capture";
        return;
    }
    button.textContent = "TIMER";
    button.classList.remove("is-active");
    button.title = "Click to schedule a timed capture";
}
function clearScheduledCapture(options = {}) {
    const silent = !!options.silent;
    const showMessage = !!options.showMessage;
    const hadCountdown = !!studioState.captureCountdownTargetAt;
    if (studioState.captureCountdownTimer) {
        clearInterval(studioState.captureCountdownTimer);
        studioState.captureCountdownTimer = null;
    }
    studioState.captureCountdownTargetAt = 0;
    setCaptureTimerButton(0, false);
    if (!silent && showMessage && hadCountdown) {
        setStudioStatus("Scheduled capture cancelled.", "info");
    }
}
function updateScheduledCaptureCountdown() {
    if (!studioState.captureCountdownTargetAt) {
        clearScheduledCapture({ silent: true });
        return;
    }
    const remainingMs = studioState.captureCountdownTargetAt - Date.now();
    if (remainingMs <= 0) {
        clearScheduledCapture({ silent: true });
        void performScheduledCapture();
        return;
    }
    setCaptureTimerButton(remainingMs / 1000, true);
}
async function performScheduledCapture() {
    try {
        setStudioStatus("Countdown finished. Capturing output...", "info");
        await uploadCurrentDecartCapture();
    } catch (error) {
        setStudioStatus(`Capture failed: ${error.message || error}`, "error");
    }
}
function cancelScheduledCapture() {
    if (!studioState.captureCountdownTargetAt) {
        setStudioStatus("Use TIMER to schedule a timed capture.", "info");
        return;
    }
    clearScheduledCapture({ showMessage: true });
}
function triggerOutputCaptureFlash() {
    const box = $("outputCameraBox");
    if (!box) return;
    box.classList.remove("capture-flash");
    void box.offsetWidth;
    box.classList.add("capture-flash");
    window.setTimeout(() => {
        box.classList.remove("capture-flash");
    }, 380);
}
async function waitMs(delay) {
    await new Promise((resolve) => window.setTimeout(resolve, delay));
}
function startCaptureTimer() {
    if (!isStudioPage()) return;
    if (studioState.captureCountdownTargetAt) {
        clearScheduledCapture({ showMessage: true });
        return;
    }
    const rawInput = window.prompt("Capture after how many seconds?", "5");
    if (rawInput === null) return;
    const seconds = Number.parseInt(String(rawInput).trim(), 10);
    if (!Number.isFinite(seconds) || seconds < 1 || seconds > 600) {
        setStudioStatus("Enter a timer value between 1 and 600 seconds.", "error");
        return;
    }
    clearScheduledCapture({ silent: true });
    studioState.captureCountdownTargetAt = Date.now() + (seconds * 1000);
    studioState.captureCountdownTimer = window.setInterval(updateScheduledCaptureCountdown, 250);
    updateScheduledCaptureCountdown();
    setStudioStatus(`Timer started for ${seconds} seconds.`, "ok");
}
async function fetchReferenceImageFile(product) {
    if (!product) throw new Error("No product selected.");
    const fetchUrl = String(product.reference_image_fetch_url || "").trim() || apiUrl("decart", `/v1/products/${encodeURIComponent(product.code)}/reference-image`);
    const response = await fetch(fetchUrl, { method: "GET" });
    if (!response.ok) {
        throw new Error(`Reference image fetch failed: HTTP ${response.status}`);
    }
    const blob = await response.blob();
    const type = blob.type || "image/jpeg";
    const extension = type.includes("png") ? "png" : "jpg";
    return new File([blob], `${product.code || "reference"}.${extension}`, { type });
}
async function applySelectedProductImage(silent = false) {
    if (!isStudioPage()) return;
    if (!studioState.decartClient) {
        if (!silent) setStudioStatus("Run DE-CART first.", "error");
        return;
    }
    const product = studioState.selectedProductPreset;
    if (!product) {
        if (!silent) setProductCodeStatus("Select a garment first.", "error");
        return;
    }
    try {
        const imageFile = await fetchReferenceImageFile(product);
        if (typeof studioState.decartClient.setImage === "function") {
            await studioState.decartClient.setImage(imageFile);
        } else if (typeof studioState.decartClient.set === "function") {
            await studioState.decartClient.set({ image: imageFile, enhance: true });
        } else {
            throw new Error("Decart garment update method is unavailable.");
        }
        if (!silent) {
            setProductCodeStatus(`Garment applied: ${product.code}`, "ok");
            setStudioStatus(`Garment applied: ${product.name}`, "ok");
        }
    } catch (error) {
        if (!silent) {
            setProductCodeStatus(`Garment apply failed: ${error.message || error}`, "error");
            setStudioStatus(`Garment apply failed: ${error.message || error}`, "error");
        } else {
            throw error;
        }
    }
}
async function uploadCurrentDecartCapture() {
    if (!isStudioPage()) return;
    const outputCamera = $("outputCamera");
    if (!outputCamera || !outputCamera.videoWidth || !outputCamera.videoHeight) {
        throw new Error("No Decart output to capture yet.");
    }
    triggerOutputCaptureFlash();
    await waitMs(80);
    setStudioStatus("Uploading capture...", "info");
    const blob = await captureFrameBlob(outputCamera, 0.95);
    const extension = blob.type && blob.type.includes("png") ? "png" : "jpg";
    const form = new FormData();
    form.append("capture_image", blob, `capture.${extension}`);
    form.append("session_id", studioState.sessionId || "");
    form.append("product_code", studioState.selectedProductPreset?.code || "");
    const response = await fetch(apiUrl("decart", "/v1/captures"), { method: "POST", body: form });
    if (!response.ok) throw new Error(`Capture upload failed: HTTP ${response.status}`);
    await response.json();
    await loadCaptureGallery();
    setStudioStatus("Capture saved to blob storage.", "ok");
}
async function captureDecartOutput() {
    if (!isStudioPage()) return;
    clearScheduledCapture({ silent: true });
    try {
        await uploadCurrentDecartCapture();
    } catch (error) {
        setStudioStatus(`Capture failed: ${error.message || error}`, "error");
    }
}
function getProfileInputValues() {
    const gender = String($("rtGender")?.value || "").trim().toLowerCase();
    const heightRaw = String($("rtHeight")?.value || "").trim();
    const weightRaw = String($("rtWeight")?.value || "").trim();
    if (!gender || !["male", "female"].includes(gender)) throw new Error("Gender is required (male/female).");
    if (!heightRaw) throw new Error("Height is required.");
    if (!weightRaw) throw new Error("Weight is required.");
    const height = Number(heightRaw);
    const weight = Number(weightRaw);
    if (!Number.isFinite(height) || height < 120 || height > 230) throw new Error("Height must be between 120 and 230 cm.");
    if (!Number.isFinite(weight) || weight < 30 || weight > 250) throw new Error("Weight must be between 30 and 250 kg.");
    return { gender, height, weight };
}
function buildRealtimeStartForm() {
    const profile = getProfileInputValues();
    const form = new FormData();
    form.append("gender", profile.gender);
    form.append("height_cm", String(profile.height));
    form.append("weight_kg", String(profile.weight));
    form.append("enable_debug", "false");
    form.append("request_decart", "false");
    form.append("decart_model", STUDIO_CONFIG.decartModel);
    return form;
}
async function ensureAnalysisSession() {
    if (studioState.sessionId) return;
    const response = await fetch(apiUrl("decart", "/v1/realtime/start"), { method: "POST", body: buildRealtimeStartForm() });
    if (!response.ok) throw new Error(`Realtime start failed: HTTP ${response.status}`);
    const started = await response.json();
    studioState.sessionId = started?.session?.session_id || null;
    if (!studioState.sessionId) throw new Error("No session id returned from API.");
    if (!studioState.intervalTimer) studioState.intervalTimer = setInterval(sendRealtimeFrame, STUDIO_CONFIG.frameIntervalMs);
    updateStudioMeta();
}
async function toggleCamera() {
    if (!isStudioPage()) return;
    const inputCamera = $("inputCamera");
    if (!inputCamera) return;
    if (studioState.stream) {
        await stopRealtimeFit({ keepCamera: false });
        return;
    }
    try {
        studioState.stream = await navigator.mediaDevices.getUserMedia({
            video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30, max: 30 } },
            audio: false,
        });
        inputCamera.srcObject = studioState.stream;
        await inputCamera.play().catch(() => undefined);
        studioState.decartMode = "off";
        await ensureAnalysisSession();
        await waitForVideoReady(inputCamera, 5000);
        await sendRealtimeFrame();
        setStudioStatus("Camera on. Analysis running.", "ok");
        updateStudioMeta();
    } catch (error) {
        setStudioStatus(`Camera or analysis start failed: ${error.message || error}`, "error");
    }
}
async function startRealtimeFit() {
    if (!isStudioPage()) return;
    if (!studioState.stream) {
        await toggleCamera();
        if (!studioState.stream) {
            setStudioStatus("Camera start failed.", "error");
            return;
        }
    }
    try {
        setDecartOutputLoading(true, "DECART CONNECTING...");
        await ensureAnalysisSession();
        await waitForVideoReady($("inputCamera"), 5000);
        if (studioState.decartClient) {
            setDecartOutputLoading(false);
            setStudioStatus("Decart is already connected.", "ok");
            return;
        }
        const mode = await connectDecartRealtime();
        studioState.decartMode = mode;
        updateStudioMeta();
        setDecartOutputLoading(false);
        setStudioStatus(`Decart connected: ${mode}`, "ok");
    } catch (error) {
        setDecartOutputLoading(false);
        studioState.decartMode = "error";
        updateStudioMeta();
        setStudioStatus(`Decart connect failed: ${error.message || error}`, "error");
    }
}
async function stopRealtimeFit(options = {}) {
    const keepCamera = !!options.keepCamera;
    const silent = !!options.silent;
    clearScheduledCapture({ silent: true });
    if (studioState.intervalTimer) {
        clearInterval(studioState.intervalTimer);
        studioState.intervalTimer = null;
    }
    if (studioState.decartClient && typeof studioState.decartClient.disconnect === "function") {
        try { await studioState.decartClient.disconnect(); } catch (_) { /* ignore */ }
    }
    studioState.decartClient = null;
    studioState.decartMode = "off";
    setDecartOutputLoading(false);
    if ($("outputCamera")) $("outputCamera").srcObject = null;
    if (studioState.sessionId) {
        try {
            const stopForm = new FormData();
            stopForm.append("reason", "user_stop");
            await fetch(apiUrl("decart", `/v1/realtime/${studioState.sessionId}/stop`), { method: "POST", body: stopForm });
        } catch (_) {
            // ignore
        }
    }
    studioState.sessionId = null;
    studioState.frameInFlight = false;
    if (!keepCamera && studioState.stream) {
        studioState.stream.getTracks().forEach((track) => track.stop());
        studioState.stream = null;
        if ($("inputCamera")) $("inputCamera").srcObject = null;
    }
    updateStudioMeta();
    if (!silent) setStudioStatus("Realtime stopped.");
}
async function connectDecartRealtime() {
    const tokenForm = new FormData();
    tokenForm.append("request_decart", "true");
    tokenForm.append("decart_enable_override", "true");
    tokenForm.append("decart_model", STUDIO_CONFIG.decartModel);
    const tokenResponse = await fetch(apiUrl("decart", "/v1/decart/client-token"), { method: "POST", body: tokenForm });
    if (!tokenResponse.ok) throw new Error(`Token request failed: HTTP ${tokenResponse.status}`);
    const tokenInfo = await tokenResponse.json();
    if (tokenInfo.mode !== "on") throw new Error(tokenInfo.reason || `Decart unavailable (mode=${tokenInfo.mode || "unknown"})`);
    if (!tokenInfo.client_token) throw new Error(`No client token returned. reason=${tokenInfo.reason || "unknown"}`);
    const sdk = await loadDecartSdk();
    const model = sdk.models.realtime(STUDIO_CONFIG.decartModel);
    const client = sdk.createDecartClient({ apiKey: tokenInfo.client_token });
    const connectOptions = {
        model,
        onRemoteStream: (remoteStream) => {
            const output = $("outputCamera");
            if (output) output.srcObject = remoteStream;
            setDecartOutputLoading(false);
        },
    };
    const initialState = {};
    if (studioState.selectedProductPreset) {
        setDecartOutputLoading(true, "LOADING GARMENT...");
        initialState.image = await fetchReferenceImageFile(studioState.selectedProductPreset);
    }
    if (getManualPromptText()) initialState.prompt = { text: getManualPromptText(), enhance: true };
    if (Object.keys(initialState).length) connectOptions.initialState = initialState;

    studioState.decartClient = await client.realtime.connect(studioState.stream, connectOptions);
    setDecartOutputLoading(false);
    return `on(${STUDIO_CONFIG.decartModel})`;
}
async function loadDecartSdk() {
    if (studioState.decartSdk) return studioState.decartSdk;
    try {
        studioState.decartSdk = await import("https://cdn.jsdelivr.net/npm/@decartai/sdk@latest/+esm");
        return studioState.decartSdk;
    } catch (error) {
        throw new Error(`Decart SDK load failed: ${error.message || error}`);
    }
}
async function fetchProductPresetFromApi(query) {
    const raw = String(query || "").trim();
    if (!raw) throw new Error("empty product query");
    try {
        return await fetchProductDetail(raw);
    } catch (_) {
        const localMatch = findCatalogItem(catalogState.items, raw);
        if (localMatch) return localMatch;
        throw new Error(`product not found: ${raw}`);
    }
}
async function resolveProductPreset(query) {
    const raw = String(query || "").trim();
    if (!raw) return null;
    try {
        const apiPreset = await fetchProductPresetFromApi(raw);
        if (apiPreset) return apiPreset;
    } catch (_) {
        // fallback below
    }
    const localCatalogMatch = findCatalogItem(catalogState.items, raw);
    if (localCatalogMatch) return localCatalogMatch;
    for (const [code, preset] of Object.entries(STUDIO_CONFIG.productPresetMap || {})) {
        const normalized = normalizePresetFromConfig(code, preset);
        if (productMatchesQuery(normalized, raw)) return normalized;
    }
    return null;
}
async function applyTargetProductCode() {
    const input = $("targetProductCode");
    const rawInput = String(input?.value || "").trim();
    if (!rawInput) {
        setProductCodeStatus("Enter product code or product name first.", "error");
        return;
    }
    try {
        setProductCodeStatus(`Loading preset: ${rawInput} ...`);
        const preset = await resolveProductPreset(rawInput);
        if (!preset) {
            studioState.selectedProductPreset = null;
            renderSelectedProductCard(null);
            setProductCodeStatus(`Unknown product: ${rawInput}`, "error");
            return;
        }
        studioState.selectedProductPreset = preset;
        renderSelectedProductCard(preset);
        const fetchUrl = String(preset.reference_image_fetch_url || "").trim();
        const refMode = fetchUrl ? "reference image ready" : "reference image missing";
        if (studioState.decartClient) {
            await applySelectedProductImage(false);
        } else {
            setProductCodeStatus(`Garment selected: ${preset.code} (${refMode}). Run DE-CART to apply.`, "ok");
        }
    } catch (error) {
        setProductCodeStatus(`Link failed: ${error.message || error}`, "error");
    }
}
async function applyDecartPrompt(silent = false) {
    if (!isStudioPage()) return;
    if (!studioState.decartClient) {
        if (!silent) setStudioStatus("Run DE-CART first.", "error");
        return;
    }
    try {
        const prompt = getManualPromptText();
        if (!prompt) {
            if (!silent) setStudioStatus("Enter a prompt first.", "error");
            return;
        }

        if (typeof studioState.decartClient.setPrompt === "function") {
            await studioState.decartClient.setPrompt(prompt);
        } else if (typeof studioState.decartClient.set === "function") {
            await studioState.decartClient.set({ prompt, enhance: true });
        } else {
            throw new Error("Decart prompt update method is unavailable.");
        }
        if (!silent) setStudioStatus("Prompt applied.", "ok");
    } catch (error) {
        if (!silent) setStudioStatus(`Prompt apply failed: ${error.message || error}`, "error");
    }
}
async function sendRealtimeFrame() {
    if (!studioState.sessionId || !studioState.stream || studioState.frameInFlight) return;
    const inputCamera = $("inputCamera");
    if (!inputCamera || !inputCamera.videoWidth || !inputCamera.videoHeight) return;
    studioState.frameInFlight = true;
    try {
        const blob = await captureFrameBlob(inputCamera, STUDIO_CONFIG.frameQuality);
        const frameForm = new FormData();
        frameForm.append("view", "auto");
        frameForm.append("frame_image", blob, `frame_${Date.now()}.jpg`);
        const frameResponse = await fetch(apiUrl("decart", `/v1/realtime/${studioState.sessionId}/frame`), { method: "POST", body: frameForm });
        if (!frameResponse.ok) throw new Error(`Frame submit failed: HTTP ${frameResponse.status}`);
        const frameResult = await frameResponse.json();
        updateAnalysisSummary(frameResult.latest);
        setStudioStatus(`Analysis updated: frame ${frameResult?.latest?.frame_index || "-"}`);
    } catch (error) {
        setStudioStatus(error.message || String(error), "error");
    } finally {
        studioState.frameInFlight = false;
    }
}
async function captureFrameBlob(videoElement, quality) {
    const canvas = document.createElement("canvas");
    canvas.width = videoElement.videoWidth;
    canvas.height = videoElement.videoHeight;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(videoElement, 0, 0, canvas.width, canvas.height);
    return new Promise((resolve, reject) => {
        canvas.toBlob((blob) => {
            if (!blob) {
                reject(new Error("Frame capture failed."));
                return;
            }
            resolve(blob);
        }, "image/jpeg", quality);
    });
}
async function initializeCatalogPages() {
    catalogState.items = await loadCatalog();
    resolveFitMateContextSnapshot();
    if (isIndexPage()) {
        bindCatalogSidebar();
        bindCatalogSearch();
        const params = new URLSearchParams(window.location.search);
        const category = String(params.get("category") || "all").toLowerCase();
        const query = String(params.get("q") || "");
        const initialCategory = ["all", "upper", "bottom", "overall"].includes(category) ? category : "all";
        if ($("catalogSearchInput")) $("catalogSearchInput").value = query;
        renderProducts(initialCategory, query);
    }
    if (isDetailPage()) {
        bindDetailTryOnControls();
        const params = new URLSearchParams(window.location.search);
        const raw = params.get("code") || params.get("id") || params.get("product") || "";
        let product = null;
        if (raw) {
            try {
                product = await fetchProductDetail(raw);
            } catch (_) {
                product = findCatalogItem(catalogState.items, raw);
            }
        }
        if (!product && catalogState.items.length) product = catalogState.items[0];
        renderDetailProduct(product);
    }
}
async function initializeStudioPage() {
    if (!isStudioPage()) return;
    setCaptureTimerButton(0, false);
    updateStudioMeta();
    renderSelectedProductCard(null);
    await loadCaptureGallery();
    if ($("analysisJson")) $("analysisJson").textContent = JSON.stringify({}, null, 2);
    const params = new URLSearchParams(window.location.search);
    const rawProduct = params.get("product") || params.get("code") || "";
    if (rawProduct && $("targetProductCode")) {
        $("targetProductCode").value = rawProduct;
        await applyTargetProductCode();
    }
    const input = $("targetProductCode");
    if (input) {
        input.addEventListener("keydown", async (event) => {
            if (event.key === "Enter") {
                event.preventDefault();
                await applyTargetProductCode();
            }
        });
    }
}
async function initializePage() {
    migrateLegacyFitMateSharedState();
    hydrateFitMateState();
    getTelemetrySessionId();
    getTelemetryAnonymousId();
    bindFitMateSharedStorageSync();
    if (!isFitMatePage()) {
        mountFitMateWidget();
        bindFitMateChrome();
    } else {
        bindFitMatePageChrome();
    }
    bindFitMateOpenPageTriggers();
    bindFitMateViewportResize();
    await initializeCatalogPages();
    await initializeStudioPage();
    bindCatalogFitMate();
    if (!isFitMatePage()) applyFitMateWindowState();
    if (!telemetryState.pageViewed) {
        telemetryState.pageViewed = true;
        void sendTelemetryEvent("fs.shop.page_viewed", {
            source_url: getCurrentPageRelativeUrl(),
        }, {
            sessionId: getTelemetryEventSessionId(),
        });
    }
}
window.addEventListener("load", () => { void initializePage(); });
window.addEventListener("beforeunload", () => {
    if (studioState.intervalTimer || studioState.sessionId || studioState.decartClient || studioState.stream) {
        void stopRealtimeFit({ keepCamera: false, silent: true });
    }
});
