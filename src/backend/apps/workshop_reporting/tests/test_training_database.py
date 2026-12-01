from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from apps.workshop_reporting import training_database as db


class TrainingDatabaseScopeTests(SimpleTestCase):
    def test_only_the_exact_base_personal_and_preview_names_match_their_owner(self):
        member = "abababababababababababababababab"
        preview = "preview_metal"
        self.assertTrue(db.owns_name(db.BASE, db.OWNER + "base"))
        self.assertTrue(db.owns_name(db.PREFIX + member, db.OWNER + member))
        self.assertTrue(db.owns_name(db.PREFIX + preview + "_012345abcdef", db.OWNER + preview))
        self.assertTrue(db.owns_name(db.PREFIX + preview + "_1796024225_012345ab", db.OWNER + preview))
        self.assertTrue(db.owns_name(db.PREFIX + "ready_metal", db.OWNER + "ready_metal"))
        for name, label in (("haiqu_erp", "base"), ("postgres", member), (db.BASE, member),
                            (db.PREFIX + member, "base"), (db.PREFIX + "preview_metal_bad", preview),
                            (db.PREFIX + "preview_sewing_012345abcdef", preview)):
            self.assertFalse(db.owns_name(name, db.OWNER + label))
        self.assertFalse(db.owns_name(db.BASE, "another campaign"))

    def test_foreign_workshop_is_rejected_before_provisioning(self):
        with patch.object(db, "read_campaign", return_value={"members": {"id": {"training": {"workshop": "METAL"}}}}):
            with self.assertRaises(CommandError):
                db.ensure_live_seat("SEWING", "id", preview=True)

    @override_settings(DEBUG=False)
    def test_service_outside_development_cannot_create_postgres_connections(self):
        with self.assertRaises(CommandError):
            db.private_connection("postgres")
