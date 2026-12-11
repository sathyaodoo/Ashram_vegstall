from odoo import api, models, tools


class IrHttp(models.AbstractModel):

    _inherit = "ir.http"

    #----------------------------------------------------------
    # Helper
    #----------------------------------------------------------

    @api.model
    @tools.ormcache()
    def _get_app_categories(self):
        """Map every installed module to the category it is filed under.

        Apps in the menu are `ir.ui.menu` records, which carry no category of
        their own; the module that declared them does. The launcher resolves
        `sale.sale_menu_root` to the `sale` module and looks it up here.

        Only the root of the category path is kept ("Accounting/Localizations"
        becomes "Accounting") so the launcher ends up with a handful of usable
        filters instead of a long tail of one-app groups.
        """
        modules = self.env['ir.module.module'].sudo().search_read(
            [('state', '=', 'installed'), ('category_id', '!=', False)],
            ['name', 'category_id'],
        )
        categories = {}
        for module in modules:
            display_name = module['category_id'][1]
            categories[module['name']] = display_name.split('/')[0].strip()
        return categories

    #----------------------------------------------------------
    # Functions
    #----------------------------------------------------------

    def session_info(self):
        result = super(IrHttp, self).session_info()
        if self.env.user._is_internal():
            result['app_categories'] = self._get_app_categories()
            result['sidebar_type'] = self.env.user.sidebar_type
            for company in self.env.user.company_ids.with_context(bin_size=True):
                result['user_companies']['allowed_companies'][company.id].update({
                    'has_appsbar_image': bool(company.appbar_image),
                })
        return result
