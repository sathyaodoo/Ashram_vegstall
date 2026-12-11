import { patch } from "@web/core/utils/patch";

import { Chatter } from "@mail/chatter/web_portal/chatter";

// Pop out attachments only when the chatter sits beside the form. Done here
// rather than with a template xpath on the popout button, which breaks the
// form on Odoo 19 builds where that button is written differently.
patch(Chatter.prototype, {
    get showsAttachmentPopout() {
        return Boolean(this.props.isChatterAside) && Boolean(super.showsAttachmentPopout);
    },
});
