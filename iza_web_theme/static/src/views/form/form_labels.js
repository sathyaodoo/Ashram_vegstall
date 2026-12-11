/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { FormRenderer } from "@web/views/form/form_renderer";
import { useEffect } from "@odoo/owl";

/**
 * Keep every form label's `for` pointing at something that exists.
 *
 * Odoo writes `<label for="<field>_<n>">` for each field on a form, but whether
 * anything ever carries that id is up to the widget beside it. A readonly field
 * renders a `<span>`; several widgets - the colour picker, the autocompletes,
 * anything that builds its own control - render an input with no id at all. The
 * label is then naming nothing, which browsers report as "Incorrect use of
 * <label for=FORM_ELEMENT>" and which costs the field both its autofill and its
 * screen-reader association.
 *
 * It cannot be settled while rendering: the label and the field are siblings,
 * and what the field puts in the DOM is only known once it is there. So the
 * sweep runs after the form has patched, and handles each label in one of three
 * ways:
 *
 *   1. The id resolves - the common case - and nothing is done.
 *   2. It does not, but the field the label sits with holds exactly one control
 *      with no id of its own. That control is what the label was always meant
 *      to name, so it adopts the id Odoo already reserved for the field. The
 *      id is free by definition: step 1 just established nothing answers to it.
 *   3. Neither, so the label is left alone. Removing `for` would be for good:
 *      OWL only re-applies it when its value changes, so a field that turns
 *      editable later would keep a label that no longer focuses it.
 *
 * Hung off the renderer rather than off `FormLabel` because a settings view
 * compiles its labels itself and never instantiates that component - and the
 * settings pages are where most of the dangling labels actually are.
 */
patch(FormRenderer.prototype, {
    setup() {
        super.setup();
        // No dependency list: a field can turn readonly and back while the
        // record is open, and each of the three cases has to be able to give
        // way to another one.
        useEffect(() => izaAlignFormLabels());
    },
});

function izaAlignFormLabels() {
    for (const label of document.querySelectorAll("label.o_form_label[for]")) {
        const id = label.getAttribute("for");
        if (document.getElementById(id)) {
            continue;
        }

        const control = izaAdoptableControl(label, id);
        if (control) {
            control.id = id;
        }
    }
}

/**
 * The one control the label was meant to name, or nothing.
 *
 * Deliberately narrow, because a wrong guess is worse than no association. The
 * candidate has to sit in the field the label is laid out with, that field has
 * to be the one the id names, and it has to be the only control there. A widget
 * rendering several inputs - a radio group, a date range - falls through, as
 * does a layout this does not recognise.
 *
 * @param {HTMLLabelElement} label
 * @param {string} id the `for` value, `<fieldName>_<n>`
 * @returns {HTMLElement|null}
 */
function izaAdoptableControl(label, id) {
    // An inner group lays the field out in the cell after the label's own; every
    // other layout the product uses keeps the two in one container.
    const cell = label.closest(".o_cell");
    const scope = (cell && cell.nextElementSibling) || label.parentElement;
    const widget = scope && scope.querySelector(".o_field_widget[name]");
    if (!widget) {
        return null;
    }

    // `<fieldName>_<n>` is how the id is built, so this confirms the label and
    // the widget are about the same field rather than two that happen to be
    // laid out together.
    if (id !== `${widget.getAttribute("name")}_${id.split("_").pop()}`) {
        return null;
    }

    // File inputs are excluded on purpose. They are hidden, and adopting the id
    // would turn the visible label into something that opens a file picker when
    // clicked - a behaviour nobody asked for, in exchange for an association the
    // widget's own button already provides.
    const controls = widget.querySelectorAll(
        "input:not([type=file]):not([type=hidden]), select, textarea"
    );
    if (controls.length !== 1 || controls[0].id) {
        return null;
    }
    return controls[0];
}
