import { patch } from "@web/core/utils/patch";

import { Thread } from '@mail/core/common/thread';

patch(Thread.prototype, {
    get orderedMessages() {
        const messages = super.orderedMessages;
        if (!this.props.showNotificationMessages) {
            return messages.filter(
                (msg) => !['user_notification', 'notification'].includes(
                    msg.message_type
                )
            );
        }
        return messages;
    },
});

Thread.props = [
    ...Thread.props,
    'showNotificationMessages?',
];
Thread.defaultProps = {
    ...Thread.defaultProps,
    showNotificationMessages: true,
};
