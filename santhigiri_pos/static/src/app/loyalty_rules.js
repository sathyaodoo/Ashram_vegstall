import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { PosOrder } from "@point_of_sale/app/models/pos_order";

/**
 * Points scheme rules on top of Odoo loyalty:
 * - whole points only (rounded down),
 * - no points earned or used on some order types (Swiggy, Zomato),
 * - a reward can need a minimum bill and be used once per bill.
 */
patch(PosOrder.prototype, {
    posPointsExcluded(program) {
        const preset = this.preset_id;
        return Boolean(
            preset && (program?.pos_excluded_preset_ids || []).some((p) => p.id === preset.id)
        );
    },

    /** The bill before any reward: what the customer would pay without it. */
    get posBillBeforeRewards() {
        return this._get_regular_order_lines().reduce(
            (sum, line) => sum + line.prices.total_included,
            0
        );
    },

    /** Why this reward cannot be used on this bill, or false. */
    posRewardRefusal(reward) {
        const program = reward.program_id;
        if (this.posPointsExcluded(program)) {
            return _t("Points cannot be used on %s orders.", this.preset_id.name);
        }
        if (
            reward.pos_once_per_order &&
            this._get_reward_lines().some((line) => line.reward_id?.id === reward.id)
        ) {
            return _t("This reward can be used only once per bill.");
        }
        const minimum = reward.pos_min_order_amount || 0;
        if (minimum > 0 && this.posBillBeforeRewards + 0.001 < minimum) {
            return _t("This reward needs a bill of %s or more.", minimum.toFixed(2));
        }
        return false;
    },

    pointsForPrograms(programs) {
        const result = super.pointsForPrograms(...arguments);
        for (const program of programs) {
            const entries = result[program.id];
            if (!entries) {
                continue;
            }
            if (this.posPointsExcluded(program)) {
                result[program.id] = [];
            } else if (program.pos_whole_points) {
                result[program.id] = entries
                    .map((entry) => ({ ...entry, points: Math.floor(entry.points + 1e-6) }))
                    .filter((entry) => entry.points > 0 || program.program_type === "coupons");
            }
        }
        return result;
    },

    getClaimableRewards() {
        return super
            .getClaimableRewards(...arguments)
            .filter((claimable) => !this.posRewardRefusal(claimable.reward));
    },

    _applyReward(reward, coupon_id, args) {
        const refusal = this.posRewardRefusal(reward);
        if (refusal) {
            return refusal;
        }
        return super._applyReward(...arguments);
    },
});
