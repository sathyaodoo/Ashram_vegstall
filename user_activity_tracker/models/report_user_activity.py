from odoo import api, fields, models


class ReportUserActivity(models.AbstractModel):
    _name = "report.user_activity_tracker.report_user_activity"
    _description = "User Activity PDF Report"

    @api.model
    def _get_report_values(self, docids, data=None):
        data = data or {}
        configs = self.env["user.activity.config"].sudo().browse(docids or []).exists()
        config = configs[:1] or self.env["user.activity.config"].sudo().get_config()

        report_date = fields.Date.to_date(data.get("report_date"))
        if not report_date:
            report_date = config._get_target_report_date()

        daily_model = self.env["user.activity.daily"].sudo()
        companies, range_label = daily_model._build_company_reports(report_date, config)

        return {
            "doc_ids": config.ids,
            "doc_model": "user.activity.config",
            "docs": config,
            "report_date": report_date,
            "report_date_label": report_date.strftime("%d %b %Y"),
            "range_label": range_label,
            "companies": companies,
        }
