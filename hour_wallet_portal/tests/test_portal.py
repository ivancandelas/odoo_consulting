# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestHourWalletPortal(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Partner = cls.env["res.partner"]
        cls.customer, cls.other = Partner.create(
            [{"name": n, "is_company": True} for n in ("Cliente", "Otro")]
        )
        cls.portal = new_test_user(cls.env, "wallet_portal", groups="base.group_portal")
        cls.portal.partner_id.parent_id = cls.customer
        cls.mine, cls.hidden, cls.draft, cls.foreign = cls.env["hour.wallet"].create(
            [
                {
                    "partner_id": partner.id, "hours_purchased": 10, "portal_visible": visible,
                    "description": text, "note": "secreto interno", "allow_non_consuming": True,
                }
                for partner, visible, text in (
                    (cls.customer, True, "Bolsa mia"), (cls.customer, False, "Bolsa oculta"),
                    (cls.customer, True, "Bolsa borrador"), (cls.other, True, "Bolsa ajena"),
                )
            ]
        )
        (cls.mine | cls.hidden | cls.foreign).action_confirm()
        project = cls.env["project.project"].create(
            {"name": "Soporte", "partner_id": cls.customer.id, "allow_timesheets": True}
        )
        employee = cls.env["hr.employee"].create({"name": "Consultor"})
        cls.env["account.analytic.line"].create(
            [
                {
                    "name": name, "project_id": project.id, "employee_id": employee.id,
                    "unit_amount": 2, "hour_wallet_id": cls.mine.id, "consumes_wallet": charged,
                }
                for name, charged in (("Ajuste cobrado", True), ("Ajuste en garantia", False))
            ]
        )

    def test_portal(self):
        self.authenticate("wallet_portal", "wallet_portal")
        self.assertIn("/my/hour_wallets", self.url_open("/my/home").text)
        page = self.url_open("/my/hour_wallets").text
        self.assertIn("Bolsa mia", page)
        for text in ("Bolsa oculta", "Bolsa borrador", "Bolsa ajena"):
            self.assertNotIn(text, page)
        detail = self.url_open(self.mine.access_url)
        self.assertIn("Ajuste cobrado", detail.text)
        self.assertIn("Ajuste en garantia", detail.text)
        self.assertNotIn("secreto interno", detail.text)
        for wallet in (self.hidden, self.draft, self.foreign):
            for suffix in ("", "?report=1"):
                response = self.url_open(wallet.access_url + suffix)
                self.assertTrue(response.url.endswith("/my/hour_wallets"))
                self.assertNotIn(wallet.name, response.text)

    def test_report(self):
        self.authenticate("wallet_portal", "wallet_portal")
        response = self.url_open(self.mine.access_url + "?report=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/pdf")

    def test_no_direct_access(self):
        with self.assertRaises(AccessError):
            self.mine.with_user(self.portal).read(["note"])

    def test_login_required(self):
        self.assertIn("/web/login", self.url_open("/my/hour_wallets").url)
