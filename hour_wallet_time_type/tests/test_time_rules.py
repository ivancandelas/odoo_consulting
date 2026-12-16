# -*- coding: utf-8 -*-
from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from odoo.addons.hour_wallet.tests.test_hour_wallet import HourWalletCase


@tagged("post_install", "-at_install")
@freeze_time("2026-11-15")
class TestTimeRules(HourWalletCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.call, cls.support, cls.work = cls.env["project.time.type"].create(
            [{"name": n} for n in ("Llamada", "Garantía", "Desarrollo")]
        )

    def rules(self, *rules):
        return {"time_rule_ids": [Command.create(r) for r in rules]}

    def call_rule(self, **vals):
        return {"time_type_id": self.call.id, "rounding_mode": "request", **vals}

    def free_wallet(self, **vals):
        return self.wallet(
            allow_non_consuming=True,
            **self.rules({"time_type_id": self.support.id, "no_charge": True}),
            **vals,
        )

    def test_no_rules_no_change(self):
        wallet = self.wallet()
        line = self.line(wallet, 0.1, time_type_id=self.call.id)
        self.assertEqual((wallet.hours_consumed, wallet.has_rounding), (0.1, False))
        wallet.action_close()
        line.time_type_id = self.work
        self.assertEqual(wallet.hours_consumed, 0.1)

    def test_calls_have_their_own_fraction(self):
        wallet = self.wallet(rounding_mode="request", **self.rules(self.call_rule()))
        same = {"task_id": self.task.id}
        self.line(wallet, 0.1, time_type_id=self.call.id, **same)
        self.line(wallet, 0.1, time_type_id=self.call.id, **same)
        self.assertEqual(wallet.hours_consumed, 0.25)
        line = self.line(wallet, 0.1, time_type_id=self.work.id, **same)
        self.line(wallet, 0.1, **same)
        self.assertEqual(wallet.hours_consumed, 0.75)
        line.time_type_id = self.call
        self.assertEqual(wallet.hours_consumed, 1)
        wallet.time_rule_ids.rounding_step = 30
        self.assertEqual(wallet.hours_consumed, 1)
        wallet.time_rule_ids.rounding_mode = "none"
        self.assertEqual(wallet.hours_consumed, 0.8)

    def test_only_calls_are_rounded(self):
        wallet = self.wallet(**self.rules(self.call_rule()))
        self.line(wallet, 0.1, time_type_id=self.call.id)
        self.line(wallet, 0.1)
        self.assertEqual((wallet.hours_consumed, wallet.has_rounding), (0.35, True))

    def test_types_without_charge(self):
        wallet = self.free_wallet()
        line = self.line(wallet, 4, time_type_id=self.support.id)
        self.assertFalse(line.consumes_wallet)
        self.assertEqual((wallet.hours_consumed, wallet.hours_included), (0, 4))
        line.time_type_id = self.work
        self.assertEqual((line.consumes_wallet, wallet.hours_consumed), (True, 4))
        line.time_type_id = self.support
        self.assertEqual(wallet.hours_consumed, 0)
        line.consumes_wallet = True
        line.name = "Se acordó cobrarla"
        self.assertEqual(wallet.hours_consumed, 4)

    def test_assigning_later(self):
        wallet = self.free_wallet()
        lines = self.line(False, 20, time_type_id=self.support.id) | self.line(
            False, 1, time_type_id=self.work.id
        )
        wizard = self.env["hour.wallet.assign.timesheets.wizard"].create(
            {"wallet_id": wallet.id, "line_ids": [Command.set(lines.ids)]}
        )
        self.assertEqual(wizard.total_selected_hours, 1)
        wizard.action_assign()
        self.assertEqual((wallet.hours_consumed, wallet.hours_included), (1, 20))

    def test_automatic_wallet(self):
        self.project.auto_assign_wallet = True
        wallet = self.free_wallet()
        line = self.line(False, 20, time_type_id=self.support.id)
        self.assertEqual((line.hour_wallet_id, line.consumes_wallet), (wallet, False))

    def test_closed_wallet(self):
        wallet = self.wallet(**self.rules(self.call_rule()))
        line = self.line(wallet, 0.1)
        wallet.action_close()
        with self.assertRaises(UserError):
            line.time_type_id = self.call

    def test_rules_are_validated(self):
        with self.assertRaises(ValidationError):
            self.wallet(**self.rules({"time_type_id": self.support.id, "no_charge": True}))
        with self.assertRaises(ValidationError):
            self.wallet(**self.rules(self.call_rule(), self.call_rule()))
        with self.assertRaises(ValidationError):
            self.wallet(**self.rules(self.call_rule(rounding_step=0)))
        wallet = self.free_wallet()
        with self.assertRaises(ValidationError):
            wallet.allow_non_consuming = False

    def test_rules_come_from_the_type(self):
        kind = self.env["hour.wallet.type"].create(
            {"name": "Póliza", "rounding_mode": "request", **self.rules(self.call_rule())}
        )
        form = Form(self.env["hour.wallet"].with_user(self.manager))
        form.partner_id = self.partner
        form.hours_purchased = 10
        form.type_id = kind
        wallet = form.save()
        self.assertEqual(wallet.time_rule_ids.time_type_id, self.call)
        self.assertEqual(wallet.time_rule_ids.rounding_step, 15)
        kind.time_rule_ids.rounding_step = 60
        self.assertEqual(wallet.time_rule_ids.rounding_step, 15)
