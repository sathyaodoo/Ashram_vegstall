/** @odoo-module **/

import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { _t } from "@web/core/l10n/translation";

const DATE_PRESETS = [
    { id: "today", label: _t("Today") },
    { id: "week", label: _t("This Week") },
    { id: "month", label: _t("This Month") },
    { id: "last_month", label: _t("Last Month") },
    { id: "quarter", label: _t("This Quarter") },
    { id: "year", label: _t("This Year") },
];

const MOVEMENT_KINDS = {
    receipt: { label: _t("Receipt"), css: "o_il_kind_in" },
    issue_in: { label: _t("From Store"), css: "o_il_kind_in" },
    return_in: { label: _t("Returned"), css: "o_il_kind_in" },
    transfer: { label: _t("Transfer In"), css: "o_il_kind_in" },
    in: { label: _t("Inward"), css: "o_il_kind_in" },
    issue: { label: _t("Issue"), css: "o_il_kind_out" },
    return: { label: _t("Return to Store"), css: "o_il_kind_out" },
    transfer_out: { label: _t("Transfer Out"), css: "o_il_kind_out" },
    delivery: { label: _t("Delivery"), css: "o_il_kind_out" },
    out: { label: _t("Outward"), css: "o_il_kind_out" },
    wastage: { label: _t("Wastage"), css: "o_il_kind_waste" },
    adjustment: { label: _t("Adjustment"), css: "o_il_kind_adj" },
};

const STATUS_LABELS = {
    ok: _t("In Stock"),
    low: _t("Below Minimum"),
    out: _t("Out of Stock"),
    excess: _t("Excess Stock"),
    idle: _t("No Movement"),
};

function toDateString(date) {
    const month = `${date.getMonth() + 1}`.padStart(2, "0");
    const day = `${date.getDate()}`.padStart(2, "0");
    return `${date.getFullYear()}-${month}-${day}`;
}

export class ItemLedger extends Component {
    static template = "santhigiri_stores.ItemLedger";
    static components = { Layout, Dropdown };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.presets = DATE_PRESETS;
        this.tableRef = useRef("table");

        this.state = useState({
            config: { locations: [], categories: [], currency: {} },
            filters: {
                date_from: "",
                date_to: "",
                location_id: false,
                categ_ids: [],
                hide_empty: true,
                moved_only: false,
            },
            statusFilter: "all",
            search: "",
            sortBy: "display_name",
            sortDir: "asc",
            rows: [],
            totals: {},
            kpi: {},
            meta: {},
            expanded: null,
            movements: {},
            loading: true,
            density: "comfortable",
        });

        onWillStart(async () => {
            const config = await this.orm.call("stores.item.ledger", "get_config", []);
            this.state.config = config;
            this.state.filters.date_from = config.date_from;
            this.state.filters.date_to = config.date_to;
            this.state.filters.location_id = config.default_location_id || false;
            await this.load();
        });
    }

    /**
     * The action manager hands us "o_action" in props.className. Forwarding it
     * is what gives the view its full-height flex layout and its scrollbar.
     */
    get rootClass() {
        return `o_item_ledger_action ${this.props.className || ""}`.trim();
    }

    // ------------------------------------------------------------------
    // Data
    // ------------------------------------------------------------------
    get payload() {
        const filters = this.state.filters;
        return {
            date_from: filters.date_from,
            date_to: filters.date_to,
            location_id: filters.location_id || false,
            categ_ids: [...filters.categ_ids],
            hide_empty: filters.hide_empty,
            moved_only: filters.moved_only,
        };
    }

    async load() {
        this.state.loading = true;
        try {
            const result = await this.orm.call("stores.item.ledger", "get_ledger", [
                this.payload,
            ]);
            this.state.rows = result.rows;
            this.state.totals = result.totals;
            this.state.kpi = result.kpi;
            this.state.meta = result.meta;
            this.state.expanded = null;
            this.state.movements = {};
        } finally {
            this.state.loading = false;
        }
    }

    async toggleRow(row) {
        if (this.state.expanded === row.id) {
            this.state.expanded = null;
            return;
        }
        this.state.expanded = row.id;
        if (!this.state.movements[row.id]) {
            this.state.movements[row.id] = await this.orm.call(
                "stores.item.ledger",
                "get_movements",
                [row.id, this.payload]
            );
        }
    }

    // ------------------------------------------------------------------
    // Filters
    // ------------------------------------------------------------------
    async applyPreset(presetId) {
        const now = new Date();
        let from = new Date(now.getFullYear(), now.getMonth(), 1);
        let to = now;
        if (presetId === "today") {
            from = now;
        } else if (presetId === "week") {
            const day = (now.getDay() + 6) % 7;
            from = new Date(now.getFullYear(), now.getMonth(), now.getDate() - day);
        } else if (presetId === "last_month") {
            from = new Date(now.getFullYear(), now.getMonth() - 1, 1);
            to = new Date(now.getFullYear(), now.getMonth(), 0);
        } else if (presetId === "quarter") {
            from = new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1);
        } else if (presetId === "year") {
            from = new Date(now.getFullYear(), 0, 1);
        }
        this.state.filters.date_from = toDateString(from);
        this.state.filters.date_to = toDateString(to);
        await this.load();
    }

    async onDateChange(field, ev) {
        this.state.filters[field] = ev.target.value;
        if (this.state.filters.date_from && this.state.filters.date_to) {
            await this.load();
        }
    }

    async onLocationChange(ev) {
        const value = ev.target.value;
        this.state.filters.location_id = value === "all" ? false : parseInt(value, 10);
        await this.load();
    }

    async toggleCategory(categoryId) {
        const selected = this.state.filters.categ_ids;
        const index = selected.indexOf(categoryId);
        if (index === -1) {
            selected.push(categoryId);
        } else {
            selected.splice(index, 1);
        }
        await this.load();
    }

    async clearCategories() {
        this.state.filters.categ_ids = [];
        await this.load();
    }

    async toggleOption(field) {
        this.state.filters[field] = !this.state.filters[field];
        await this.load();
    }

    setStatusFilter(status) {
        this.state.statusFilter = this.state.statusFilter === status ? "all" : status;
        // The cards sit above the table: without this the filter looks dead
        // on a long page because the result is below the fold.
        this.tableRef.el?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    }

    onSearchInput(ev) {
        this.state.search = ev.target.value;
    }

    onSearchKeydown(ev) {
        if (ev.key === "Escape") {
            this.clearSearch();
        }
    }

    clearSearch() {
        this.state.search = "";
    }

    /**
     * Every word typed must appear in the item's code, name, category, HSN
     * or unit, in any order: "rice raw" finds "Raw rice".
     */
    matchesSearch(row) {
        const words = this.state.search.toLowerCase().split(/\s+/).filter(Boolean);
        if (!words.length) {
            return true;
        }
        const haystack = [row.code, row.display_name, row.category, row.hsn, row.uom]
            .filter(Boolean)
            .join(" ")
            .toLowerCase();
        return words.every((word) => haystack.includes(word));
    }

    sortOn(field) {
        if (this.state.sortBy === field) {
            this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        } else {
            this.state.sortBy = field;
            this.state.sortDir = field === "display_name" || field === "category"
                ? "asc"
                : "desc";
        }
    }

    sortIcon(field) {
        if (this.state.sortBy !== field) {
            return "fa fa-sort o_il_sort_idle";
        }
        return this.state.sortDir === "asc" ? "fa fa-sort-asc" : "fa fa-sort-desc";
    }

    // ------------------------------------------------------------------
    // Derived data
    // ------------------------------------------------------------------
    get visibleRows() {
        const status = this.state.statusFilter;
        let rows = this.state.rows.filter(
            (row) => (status === "all" || row.status === status) && this.matchesSearch(row)
        );
        const field = this.state.sortBy;
        const direction = this.state.sortDir === "asc" ? 1 : -1;
        rows = [...rows].sort((left, right) => {
            const a = left[field];
            const b = right[field];
            if (typeof a === "string" || typeof b === "string") {
                return `${a}`.localeCompare(`${b}`) * direction;
            }
            return ((a || 0) - (b || 0)) * direction;
        });
        return rows;
    }

    get visibleTotals() {
        const totals = {
            opening: 0, receipt: 0, issue: 0, closing: 0,
            opening_value: 0, receipt_value: 0, issue_value: 0, closing_value: 0,
        };
        for (const row of this.visibleRows) {
            for (const key of Object.keys(totals)) {
                totals[key] += row[key] || 0;
            }
        }
        return totals;
    }

    /** The legend and the status filter, in one row of chips. */
    get statusChips() {
        const kpi = this.state.kpi;
        return [
            { key: "all", label: _t("All"), count: kpi.items || 0,
              title: _t("Show every item") },
            { key: "ok", label: _t("In stock"), count: kpi.ok_count || 0,
              title: _t("Closing balance above the minimum level") },
            { key: "low", label: _t("Below minimum"), count: kpi.low_count || 0,
              title: _t("Closing balance under the minimum level of its reordering rule") },
            { key: "out", label: _t("Out of stock"), count: kpi.out_count || 0,
              title: _t("Nothing left in this location") },
            { key: "excess", label: _t("Excess stock"), count: kpi.excess_count || 0,
              title: _t("Closing balance over the maximum level of its reordering rule") },
            { key: "idle", label: _t("No movement"), count: kpi.idle_count || 0,
              title: _t("No receipt and no issue in this period") },
        ].map((chip) => ({ ...chip, disabled: chip.key !== "all" && !chip.count }));
    }

    get selectedCategoryLabel() {
        const count = this.state.filters.categ_ids.length;
        if (!count) {
            return _t("All Categories");
        }
        if (count === 1) {
            const category = this.state.config.categories.find(
                (c) => c.id === this.state.filters.categ_ids[0]
            );
            return category ? category.name : _t("1 Category");
        }
        return _t("%s Categories", count);
    }

    barShare(row) {
        const total = (row.receipt || 0) + (row.issue || 0);
        if (!total) {
            return { receipt: 0, issue: 0 };
        }
        return {
            receipt: Math.round(((row.receipt || 0) / total) * 100),
            issue: Math.round(((row.issue || 0) / total) * 100),
        };
    }

    // ------------------------------------------------------------------
    // Formatting
    // ------------------------------------------------------------------
    formatQty(value) {
        const number = value || 0;
        return number.toLocaleString(undefined, {
            minimumFractionDigits: 0,
            maximumFractionDigits: 3,
        });
    }

    formatMoney(value) {
        const currency = this.state.config.currency || {};
        const digits = currency.digits === undefined ? 2 : currency.digits;
        const amount = (value || 0).toLocaleString(undefined, {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits,
        });
        const symbol = currency.symbol || "";
        return currency.position === "after"
            ? `${amount} ${symbol}`.trim()
            : `${symbol} ${amount}`.trim();
    }

    formatInt(value) {
        return (value || 0).toLocaleString();
    }

    kindLabel(kind) {
        return (MOVEMENT_KINDS[kind] || MOVEMENT_KINDS.in).label;
    }

    kindClass(kind) {
        return (MOVEMENT_KINDS[kind] || MOVEMENT_KINDS.in).css;
    }

    statusLabel(status) {
        return STATUS_LABELS[status] || status;
    }

    // ------------------------------------------------------------------
    // Actions
    // ------------------------------------------------------------------
    async openMoves(row, ev) {
        ev.stopPropagation();
        const action = await this.orm.call("stores.item.ledger", "action_open_moves", [
            row.id,
            this.payload,
        ]);
        this.action.doAction(action);
    }

    async openProduct(row, ev) {
        ev.stopPropagation();
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "product.product",
            res_id: row.id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    async openDocument(line, ev) {
        ev.stopPropagation();
        if (!line.picking_id) {
            return;
        }
        const action = await this.orm.call(
            "stores.item.ledger",
            "action_open_document",
            ["stock.picking", line.picking_id]
        );
        this.action.doAction(action);
    }

    async printPdf() {
        const action = await this.orm.call("stores.item.ledger", "action_print_pdf", [
            this.payload,
        ]);
        this.action.doAction(action);
    }

    exportCsv() {
        const rows = this.visibleRows;
        if (!rows.length) {
            this.notification.add(_t("Nothing to export with the current filters."), {
                type: "warning",
            });
            return;
        }
        const headers = [
            "Code", "Item", "Category", "HSN", "UoM", "Pack Size",
            "Opening", "Receipt", "Issue", "Closing", "Unit Cost",
            "Closing Value", "Minimum Level", "Maximum Level", "Movements",
            "Last Movement", "Status",
        ];
        const escape = (value) => `"${`${value === undefined || value === false ? "" : value}`.replace(/"/g, '""')}"`;
        const body = rows.map((row) => [
            row.code, row.display_name, row.category, row.hsn, row.uom, row.pack,
            row.opening, row.receipt, row.issue, row.closing, row.cost,
            row.closing_value, row.min_level, row.max_level, row.moves,
            row.last_move, this.statusLabel(row.status),
        ].map(escape).join(","));
        const meta = this.state.meta;
        const title = [
            escape(`Item Ledger - ${meta.location_name || ""}`),
            escape(`${meta.date_from} to ${meta.date_to}`),
        ].join(",");
        const csv = [title, "", headers.map(escape).join(","), ...body].join("\n");
        const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = `item_ledger_${meta.date_from}_${meta.date_to}.csv`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(link.href);
    }

    toggleDensity() {
        this.state.density =
            this.state.density === "comfortable" ? "compact" : "comfortable";
    }
}

registry.category("actions").add("santhigiri_stores.item_ledger", ItemLedger);
