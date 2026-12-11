/** @odoo-module **/

import { useRef, useState } from "@odoo/owl";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { registry } from "@web/core/registry";
import { useFileUploader } from "@web/core/utils/files";
import {
    Many2ManyBinaryField,
    many2ManyBinaryField,
} from "@web/views/fields/many2many_binary/many2many_binary_field";

/**
 * The stock attachment field, with a Take Photo button beside Attach.
 *
 * The button is a file input with `capture`, which is what makes a phone
 * open its camera straight away instead of the file picker; the picture it
 * takes is uploaded and linked exactly as an attached file is. Only offered
 * on a phone or tablet: a desktop browser ignores `capture` and would show
 * the same file picker as Attach under a misleading name.
 */
export class Many2ManyBinaryCameraField extends Many2ManyBinaryField {
    static template = "iza_attendance.Many2ManyBinaryCameraField";

    setup() {
        super.setup();
        this.uploadFiles = useFileUploader();
        this.cameraInput = useRef("camera-input");
        this.canCapture = isMobileOS();
        this.cameraState = useState({ uploading: false });
    }

    onTakePhoto() {
        this.cameraInput.el.click();
    }

    async onPhotoTaken(ev) {
        const files = [...ev.target.files];
        if (!files.length) {
            return;
        }
        this.cameraState.uploading = true;
        try {
            const uploaded = await this.uploadFiles("/web/binary/upload_attachment", {
                csrf_token: odoo.csrf_token,
                ufile: files,
                model: this.props.record.resModel,
                id: this.props.record.resId || 0,
            });
            if (uploaded) {
                await this.onFileUploaded(uploaded);
            }
        } finally {
            // Cleared so a second photo with the same generated name still
            // fires a change.
            ev.target.value = null;
            this.cameraState.uploading = false;
        }
    }
}

registry.category("fields").add("iza_many2many_binary_camera", {
    ...many2ManyBinaryField,
    component: Many2ManyBinaryCameraField,
});
