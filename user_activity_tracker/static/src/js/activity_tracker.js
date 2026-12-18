/** @odoo-module **/

const HEARTBEAT_URL = "/user_activity/heartbeat";
const END_SESSION_URL = "/user_activity/end_session";

const HEARTBEAT_INTERVAL_MS = 60 * 1000;
const CLIENT_IDLE_MS = 5 * 60 * 1000;
const STORAGE_KEY = "user_activity_browser_key";

function uuidLike() {
    if (window.crypto && window.crypto.randomUUID) {
        return window.crypto.randomUUID();
    }
    return `${Date.now()}-${Math.random().toString(16).slice(2)}-${Math.random().toString(16).slice(2)}`;
}

function getBrowserKey() {
    try {
        let key = window.localStorage.getItem(STORAGE_KEY);
        if (!key) {
            key = uuidLike();
            window.localStorage.setItem(STORAGE_KEY, key);
        }
        return key;
    } catch {
        return uuidLike();
    }
}

let lastInteraction = Date.now();
let requestInFlight = false;
let endingSession = false;
let explicitLogout = false;

function markActive() {
    lastInteraction = Date.now();
}

async function sendHeartbeat() {
    if (requestInFlight || endingSession) {
        return;
    }
    if (document.visibilityState !== "visible") {
        return;
    }
    if (Date.now() - lastInteraction > CLIENT_IDLE_MS) {
        return;
    }

    requestInFlight = true;
    try {
        await fetch(HEARTBEAT_URL, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                jsonrpc: "2.0",
                method: "call",
                params: {
                    browser_key: getBrowserKey(),
                },
                id: null,
            }),
            keepalive: true,
        });
    } catch (error) {
        // Tracking must never interrupt normal Odoo usage.
        console.debug("user activity heartbeat failed", error);
    } finally {
        requestInFlight = false;
    }
}

function sendSessionEnd(reason = "page_unload") {
    if (endingSession) {
        return;
    }
    endingSession = true;

    const payload = JSON.stringify({
        browser_key: getBrowserKey(),
        reason,
    });

    try {
        if (navigator.sendBeacon) {
            const blob = new Blob([payload], { type: "application/json" });
            const queued = navigator.sendBeacon(END_SESSION_URL, blob);
            if (queued) {
                return;
            }
        }
    } catch (error) {
        console.debug("user activity beacon failed", error);
    }

    // Fallback for browsers that do not support/queue sendBeacon.
    try {
        fetch(END_SESSION_URL, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
            },
            body: payload,
            keepalive: true,
        }).catch(() => {});
    } catch {
        // Never interfere with leaving/logging out of Odoo.
    }
}

function detectExplicitLogout(event) {
    const target = event.target instanceof Element ? event.target : null;
    const link = target ? target.closest("a[href]") : null;
    if (!link) {
        return;
    }

    const href = link.getAttribute("href") || "";
    if (href.includes("/web/session/logout")) {
        explicitLogout = true;
        sendSessionEnd("logout");
    }
}

function startTracker() {
    if (window.__userActivityTrackerStarted) {
        return;
    }
    window.__userActivityTrackerStarted = true;

    const events = ["keydown", "click", "scroll", "touchstart", "pointermove"];
    for (const eventName of events) {
        window.addEventListener(eventName, markActive, { passive: true });
    }

    // Capture logout link before normal navigation happens.
    document.addEventListener("click", detectExplicitLogout, true);

    document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible") {
            endingSession = false;
            markActive();
            sendHeartbeat();
        }
    });

    // pagehide is preferred over beforeunload. It works with modern browser
    // lifecycle handling and lets navigator.sendBeacon finish after the page exits.
    window.addEventListener("pagehide", () => {
        if (!explicitLogout) {
            sendSessionEnd("page_unload");
        }
    });

    markActive();
    sendHeartbeat();
    window.setInterval(sendHeartbeat, HEARTBEAT_INTERVAL_MS);
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startTracker, { once: true });
} else {
    startTracker();
}
