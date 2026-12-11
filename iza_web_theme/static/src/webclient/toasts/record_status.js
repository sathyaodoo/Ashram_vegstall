/** @odoo-module **/

/**
 * Working out "what is this record's status?" for a model nobody told us
 * about.
 *
 * Three signals, in order of how much they can be trusted:
 *
 *  1. The field the form drives its statusbar with. If a form shows a
 *     statusbar, that field *is* the record's status - no guessing involved.
 *  2. A conventional status field that is actually loaded on the record.
 *  3. Any selection or many2one field whose name ends in _state / _status /
 *     _stage_id, which is how custom models almost always spell it.
 *
 * Nothing here is model-specific, which is the point: a table added tomorrow
 * gets status detection for free.
 */

// Conventional names, most specific first. `kanban_state` is deliberately
// absent: it is the red/green "blocked / ready" marker, not the record's
// position in its workflow, and announcing it would be noise.
const STATUS_FIELD_NAMES = [
    "state",
    "status",
    "x_state",
    "x_status",
    "stage_id",
    "x_stage_id",
    "x_studio_stage_id",
];

// `_stage` is deliberately loose: a model is free to name its workflow field
// anything ending that way - `project_stage`, `approval_stage` - and none of
// the exact names above would match. The selection/many2one type filter below
// is what stops a suffix this broad picking up something that is not a status.
const STATUS_FIELD_SUFFIXES = ["_state", "_status", "_stage_id", "_stage"];

const STATUS_FIELD_TYPES = ["selection", "many2one"];

/**
 * @param {Object} record a relational model record
 * @param {Object} [fieldNodes] archInfo.fieldNodes of the current view, if any
 * @returns {string|null} the name of the field holding the status
 */
export function findStatusField(record, fieldNodes) {
    if (!record || !record.fields) {
        return null;
    }
    const fields = record.fields;
    const data = record.data || {};

    if (fieldNodes) {
        for (const node of Object.values(fieldNodes)) {
            if (node && node.widget === "statusbar" && node.name in fields) {
                return node.name;
            }
        }
    }

    for (const name of STATUS_FIELD_NAMES) {
        if (name in fields && name in data && isStatusType(fields[name])) {
            return name;
        }
    }

    for (const [name, field] of Object.entries(fields)) {
        if (!(name in data) || !isStatusType(field)) {
            continue;
        }
        if (STATUS_FIELD_SUFFIXES.some((suffix) => name.endsWith(suffix))) {
            return name;
        }
    }
    return null;
}

function isStatusType(field) {
    return !!field && STATUS_FIELD_TYPES.includes(field.type);
}

/**
 * Read a status field as something both comparable and printable.
 *
 * @returns {{value: *, label: string}|null} `value` is what to compare
 *  between renders (a selection key or a record id); `label` is what to show
 *  a human.
 */
export function readStatus(record, fieldName) {
    if (!record || !fieldName || !(fieldName in (record.data || {}))) {
        return null;
    }
    const field = record.fields[fieldName];
    const raw = record.data[fieldName];

    if (raw === false || raw === undefined || raw === null) {
        return { value: false, label: "" };
    }
    if (field && field.type === "selection") {
        const option = (field.selection || []).find((entry) => entry[0] === raw);
        return { value: raw, label: option ? option[1] : String(raw) };
    }
    // many2one: [id, display_name] in this version, but an object shape has
    // been used before - handle both rather than betting on one.
    if (Array.isArray(raw)) {
        return { value: raw[0], label: raw[1] || "" };
    }
    if (typeof raw === "object") {
        return {
            value: raw.id ?? raw.resId,
            label: raw.display_name || raw.displayName || "",
        };
    }
    return { value: raw, label: String(raw) };
}

/** A human-facing name for the record, or "" when it has nothing to show. */
export function recordName(record) {
    const data = (record && record.data) || {};
    for (const key of ["display_name", "name", "reference", "number", "code"]) {
        const value = data[key];
        if (typeof value === "string" && value.trim()) {
            return value.trim();
        }
    }
    return "";
}

/**
 * Remembers each record's status so a change can be spotted after the fact.
 *
 * Dirty records are skipped on purpose. While a user is mid-edit the new value
 * is already in `record.data`, so snapshotting it would erase the very
 * baseline the comparison needs, and the change would go unannounced the
 * moment it was saved.
 */
export class StatusTracker {
    constructor(fieldNodes) {
        this.fieldNodes = fieldNodes;
        this.baseline = new Map();
    }

    /** Remember the current status of every clean record passed in. */
    snapshot(records) {
        for (const record of records || []) {
            if (!record || record.dirty || !record.resId) {
                continue;
            }
            const field = findStatusField(record, this.fieldNodes);
            if (!field) {
                continue;
            }
            const status = readStatus(record, field);
            if (status) {
                this.baseline.set(record.resId, { field, value: status.value });
            }
        }
    }

    /**
     * Compare a record against its baseline and adopt the new value.
     *
     * @returns {{label: string}|null} the new status when it changed, else null
     */
    diff(record) {
        if (!record || !record.resId) {
            return null;
        }
        const field = findStatusField(record, this.fieldNodes);
        if (!field) {
            return null;
        }
        const status = readStatus(record, field);
        if (!status) {
            return null;
        }
        const previous = this.baseline.get(record.resId);
        this.baseline.set(record.resId, { field, value: status.value });
        if (!previous || previous.field !== field || previous.value === status.value) {
            return null;
        }
        return status.label ? status : null;
    }

    forget() {
        this.baseline.clear();
    }
}

/**
 * Every loaded record of a list or kanban, whether or not it is grouped.
 *
 * Lives here, with the other view-agnostic helpers, so the kanban patch does
 * not have to import from the list patch just to reuse it.
 */
export function loadedRecords(root) {
    if (!root) {
        return [];
    }
    if (root.records) {
        return root.records;
    }
    if (root.groups) {
        return root.groups.flatMap(
            (group) => (group.list && group.list.records) || group.records || []
        );
    }
    return [];
}
