import { patch } from '@web/core/utils/patch';

import { BlockUI } from '@web/core/ui/block_ui';

/**
 * Point the blocking loader at the theme's markup.
 *
 * Every node of core's `web.BlockUI` is replaced, so an extension would be one
 * xpath swapping the whole body - pointing the class at a template of our own
 * says the same thing more plainly. OWL resolves `Component.template` by name
 * when the component renders, so reassigning it is enough - and it is the whole
 * patch:
 * no method is overridden, so the block states, the event bus, the message
 * timers and the progressive "still loading" copy all keep working exactly as
 * core wrote them.
 *
 * Assigning the static property rather than calling `patch()` is deliberate.
 * `patch()` is for behaviour; this changes only which template is rendered, and
 * routing it through a prototype patch would say otherwise.
 */
BlockUI.template = 'iza_web_theme.BlockUI';

/**
 * Hold back the first message, keep every one after it.
 *
 * Core writes "Loading..." the instant the overlay opens, then escalates every
 * twenty seconds - "Still loading...", "Please be patient", and eventually a
 * suggestion to press F5. The first one says nothing the mark does not already
 * say, and the brief asks for the loader to carry no text; the later ones are
 * real reassurance during a wait long enough to worry someone, and dropping
 * them would take away something the product does for the user today.
 *
 * So the message element is rendered from the second message on. `index` is
 * the only thing core does not already expose on the state, which is why this
 * wraps `replaceMessage` rather than reading the text - the strings are
 * translated, so matching on them would work in English only.
 */
patch(BlockUI.prototype, {
    setup() {
        super.setup();
        this.state.izaShowMessage = false;
    },

    replaceMessage(index) {
        super.replaceMessage(index);
        this.state.izaShowMessage = index > 0;
    },

    // A caller's own message (e.g. the import blocker) is shown at once.
    block(ev) {
        super.block(ev);
        if (ev?.detail?.message) {
            this.state.izaShowMessage = true;
        }
    },

    // Every block starts silent again.
    unblock() {
        super.unblock();
        this.state.izaShowMessage = false;
    },
});
