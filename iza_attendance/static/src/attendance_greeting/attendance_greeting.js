/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { RecordSelector } from "@web/core/record_selectors/record_selector";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { isIosApp } from "@web/core/browser/feature_detection";
import { formatFloatTime } from "@web/views/fields/formatters";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { ActivityMenu } from "@hr_attendance/components/attendance_menu/attendance_menu";

const { DateTime } = luxon;

/**
 * Greeting for the current hour, with an icon and a colour tone to match it.
 */
function getGreeting(hour) {
    if (hour < 12) {
        return { text: _t("Good morning"), icon: "fa-sun-o", tone: "morning" };
    }
    if (hour < 17) {
        return { text: _t("Good afternoon"), icon: "fa-sun-o", tone: "afternoon" };
    }
    return { text: _t("Good evening"), icon: "fa-moon-o", tone: "evening" };
}

/**
 * Resolves with the browser position, or with an empty object when it is not
 * available, so the check in never depends on the user granting it.
 */
function getCoordinates() {
    // The iOS app lacks permissions to call `getCurrentPosition`.
    if (isIosApp() || !navigator.geolocation) {
        return Promise.resolve({});
    }
    return new Promise((resolve) => {
        navigator.geolocation.getCurrentPosition(
            ({ coords: { latitude, longitude } }) => resolve({ latitude, longitude }),
            () => resolve({}),
            { enableHighAccuracy: true, timeout: 10000 }
        );
    });
}

export class AttendanceGreetingDialog extends Component {
    static components = { Dialog, RecordSelector };
    static template = "iza_attendance.AttendanceGreetingDialog";
    static props = {
        attendance: Object,
        onToggle: Function,
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.action = useService("action");
        this.userName = user.name;
        this.avatarUrl = `/web/image/res.users/${user.userId}/avatar_128`;
        this.state = useState({
            now: DateTime.now(),
            busy: false,
            tab: "attendance",
            // Only filled once the check out has actually been attempted:
            // the dialog greets, it does not open on a complaint.
            blockers: null,
            checking: false,
            // Counts the refused attempts. Used as the alert's key, so a
            // second refusal rebuilds the node and replays its animation
            // instead of leaving the click with no visible answer.
            refusals: 0,
            // Client visits. Loaded the first time the tab is opened rather
            // than with the dialog: most openings are a check in or a check
            // out, and those should not wait on a project list.
            visit: null,
            visitBusy: false,
            visitError: null,
            // `false` rather than null or undefined: that is what
            // `RecordSelector` means by "nothing picked", and what it hands
            // back when the field is cleared.
            projectId: false,
            // Birthdays and today's time off for the HR banners. Fetched
            // alongside the dialog rather than before it, so the check in
            // never waits on them; the server answers with nothing for anyone
            // but an Employees Administrator.
            birthdays: [],
            leaves: [],
            canOpenLeaves: false,
        });
        onMounted(() => {
            this.clock = setInterval(() => (this.state.now = DateTime.now()), 1000);
        });
        onWillUnmount(() => clearInterval(this.clock));
        this.orm.silent
            .call("res.users", "iza_attendance_hr_banners", [[]])
            .then((banners) => Object.assign(this.state, banners))
            // The banners are a courtesy; a failure leaves the dialog as it was.
            .catch(() => {});
    }

    /**
     * How long each person is away, as the leave banner says it: the part of
     * today for a half day or a few hours, otherwise the last day off.
     */
    leaveWhen(leave) {
        if (leave.partial) {
            return leave.partial;
        }
        const until = DateTime.fromISO(leave.date_to);
        if (until.hasSame(DateTime.now(), "day")) {
            return _t("Today only");
        }
        return _t("Until %s", until.toFormat("ccc, d LLL"));
    }

    openLeaves() {
        this.props.close();
        this.action.doAction("hr_holidays.hr_leave_action_action_approve_department");
    }

    /**
     * When each birthday falls, as the banner says it: "Today", "Tomorrow",
     * or the weekday and date for the rest of the week.
     */
    birthdayWhen(birthday) {
        if (birthday.days === 0) {
            return _t("Today");
        }
        if (birthday.days === 1) {
            return _t("Tomorrow");
        }
        return DateTime.fromISO(birthday.next_birthday).toFormat("ccc, d LLL");
    }

    get hasBirthdayToday() {
        return this.state.birthdays.some((birthday) => birthday.days === 0);
    }

    openBirthdays() {
        this.props.close();
        this.action.doAction("iza_attendance.hr_employee_action_birthday");
    }

    get greeting() {
        return getGreeting(this.state.now.hour);
    }

    get time() {
        return this.state.now.toLocaleString(DateTime.TIME_WITH_SECONDS);
    }

    get date() {
        return this.state.now.toLocaleString(DateTime.DATE_HUGE);
    }

    /**
     * The tasks standing between the employee and their check out, or null
     * when there are none to answer for.
     */
    get blockingTasks() {
        const tasks = this.state.blockers && this.state.blockers.tasks;
        return tasks && tasks.count ? tasks : null;
    }

    get untoldTaskCount() {
        const blocking = this.blockingTasks;
        return blocking ? blocking.count - blocking.tasks.length : 0;
    }

    /**
     * The client visit standing between the employee and their check out, or
     * null. A visit left open outlives the day it was made on, so it is worth
     * stopping the check out over rather than mending afterwards.
     */
    get blockingVisit() {
        return (this.state.blockers && this.state.blockers.visit) || null;
    }

    get openVisit() {
        return (this.state.visit && this.state.visit.open) || null;
    }

    get visitsToday() {
        return (this.state.visit && this.state.visit.today) || [];
    }

    /**
     * Whether the employee is on the clock, as the Client Visit tab should
     * read it. The prop is what the systray knew when the dialog opened; once
     * the tab has asked the server, that answer is the better one - a check in
     * made in another tab should not leave this one refusing.
     */
    get isCheckedIn() {
        return this.state.visit
            ? this.state.visit.checkedIn
            : this.props.attendance.checkedIn;
    }

    /**
     * Stamping in needs a project and an attendance to sit inside. Both are
     * also enforced on the server - this only spares the employee a click that
     * was always going to be refused.
     */
    get canVisitIn() {
        return Boolean(
            this.isCheckedIn &&
                this.state.projectId &&
                !this.openVisit &&
                !this.state.visitBusy
        );
    }

    /**
     * Stamping out needs the visit written up. The server refuses without it
     * either way; holding the button is what makes the refusal legible before
     * the click rather than after it.
     */
    get canVisitOut() {
        return Boolean(
            this.openVisit && this.openVisit.has_report && !this.state.visitBusy
        );
    }

    /**
     * Open the visit on top of this dialog, so the report can be written
     * without losing the attendance the employee came here for.
     *
     * `FormViewDialog` rather than an act_window with `target: "new"`: both
     * put the form in a dialog, but only this one hands the dialog an
     * `onExpand`, which is what draws the link out to the record's own page in
     * the title bar, beside the maximize toggle. An action dialog leaves that
     * slot empty, and the record can then only be reached by closing the
     * dialog and finding it in the list.
     */
    openVisitRecord() {
        const visit = this.openVisit;
        if (!visit) {
            return;
        }
        this.dialog.add(
            FormViewDialog,
            {
                resModel: "iza.client.visit",
                resId: visit.id,
                title: _t("Client Visit"),
                size: "lg",
            },
            {
                // Whether Visit out is allowed depends on what was just
                // written in there, so the tab re-reads itself on the way back.
                onClose: () => this.loadVisitState(),
            }
        );
    }

    /**
     * Open a blocking task on top of this dialog, so its stage can be moved
     * on without losing the check out the employee came here for. Same
     * `FormViewDialog` as the visit record, for the same expand link.
     */
    openTask(task) {
        this.dialog.add(
            FormViewDialog,
            {
                resModel: "project.task",
                resId: task.id,
                title: _t("Task"),
                size: "lg",
            },
            {
                // The stage may have moved in there, so the refusal is
                // re-read on the way back rather than left describing a task
                // that is no longer in progress.
                onClose: () => this.loadBlockers(),
            }
        );
    }

    /** A server datetime as a clock reading in the user's own timezone. */
    formatTime(value) {
        return value ? deserializeDateTime(value).toFormat("HH:mm") : "";
    }

    formatDuration(hours) {
        return formatFloatTime(hours || 0);
    }

    onProjectSelected(resId) {
        this.state.projectId = resId || false;
    }

    async setTab(tab) {
        this.state.tab = tab;
        if (tab === "visit" && !this.state.visit) {
            await this.loadVisitState();
        }
    }

    async loadVisitState() {
        this.state.visitBusy = true;
        try {
            this.state.visit = await this.orm.call(
                "res.users",
                "iza_client_visit_state",
                [[]]
            );
        } finally {
            this.state.visitBusy = false;
        }
    }

    /**
     * Runs one of the two visit calls and keeps the tab on the answer it gets
     * back. Both return the whole tab state, so a stamp and a reload are the
     * same update and the two can never drift apart.
     */
    async stampVisit(method, args) {
        this.state.visitBusy = true;
        this.state.visitError = null;
        try {
            const coordinates = await getCoordinates();
            this.state.visit = await this.orm.call("res.users", method, [
                [],
                ...args,
                coordinates.latitude,
                coordinates.longitude,
            ]);
            this.state.projectId = false;
            // The check out may have been held by this visit. Whatever was
            // decided before the stamp no longer describes what is true now.
            this.state.blockers = null;
        } catch (error) {
            // Shown in the tab rather than thrown at the error service: the
            // refusals here are expected answers, not faults.
            this.state.visitError =
                (error.data && error.data.message) || error.message || String(error);
        } finally {
            this.state.visitBusy = false;
        }
    }

    onVisitIn() {
        return this.stampVisit("iza_client_visit_in", [this.state.projectId]);
    }

    onVisitOut() {
        return this.stampVisit("iza_client_visit_out", []);
    }

    async loadBlockers() {
        this.state.checking = true;
        try {
            this.state.blockers = await this.orm.call(
                "res.users",
                "iza_attendance_checkout_blockers",
                [[]]
            );
        } finally {
            this.state.checking = false;
        }
    }

    async onToggle() {
        if (this.props.attendance.checkedIn) {
            // Asked on every attempt rather than once, so a task closed in
            // another tab lets the next click through.
            await this.loadBlockers();
            if (this.blockingTasks || this.blockingVisit) {
                this.state.refusals++;
                // An open visit is answered where it can be closed. Dropping
                // the cached state first, so the tab is rebuilt from the same
                // read the refusal came from.
                if (this.blockingVisit && !this.blockingTasks) {
                    this.state.visit = null;
                    await this.setTab("visit");
                }
                return;
            }
        }
        this.state.busy = true;
        try {
            await this.props.onToggle();
            this.props.close();
        } finally {
            this.state.busy = false;
        }
    }
}

export class IzaAttendanceMenu extends ActivityMenu {
    static template = "iza_attendance.AttendanceMenu";

    setup() {
        super.setup();
        this.dialogService = useService("dialog");
        this.notification = useService("notification");
    }

    async openGreeting() {
        await this.searchReadEmployee();
        this.dialogService.add(AttendanceGreetingDialog, {
            attendance: {
                checkedIn: this.state.checkedIn,
                isFirstAttendance: this.isFirstAttendance,
                lastCheckIn: this.lastCheckIn,
                hoursToday: this.hoursToday,
                lastAttendanceWorkedHours: this.lastAttendanceWorkedHours,
            },
            onToggle: () => this.signInOut(),
        });
    }

    /**
     * Same as the stock systray, but awaitable, so the dialog can show a busy
     * state and close only once the attendance is recorded.
     */
    async signInOut() {
        // As in the stock systray, the position is only asked for when the
        // company tracks devices: the server discards it otherwise.
        const trackingEnabled = this.employee && this.employee.device_tracking_enabled;
        const coordinates = trackingEnabled ? await getCoordinates() : {};
        // The route answers with the refreshed employee data, so no second
        // round trip is needed to read the new state.
        this.employee = await rpc("/hr_attendance/systray_check_in_out", coordinates);
        this._searchReadEmployeeFill();
        if (this.state.checkedIn) {
            this.notification.add(
                _t("Checked in at %s. Have a productive day!", this.lastCheckIn),
                { type: "success" }
            );
        } else {
            this.notification.add(
                _t("Checked out. You worked %s today. See you soon!", this.hoursToday),
                { type: "info" }
            );
        }
    }
}

registry
    .category("systray")
    .add("hr_attendance.attendance_menu", { Component: IzaAttendanceMenu }, { sequence: 101, force: true });
