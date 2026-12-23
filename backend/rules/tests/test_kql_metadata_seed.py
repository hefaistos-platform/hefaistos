import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from rules.models import KQLField, KQLTable


class KQLMetadataSeedTests(TestCase):
    def test_default_populates_documented_tables_and_is_idempotent(self):
        call_command("populate_kql_metadata")
        self.assertGreaterEqual(KQLTable.objects.count(), 23)
        self.assertGreaterEqual(KQLField.objects.count(), 1000)
        for table, field in (
            ("SecurityEvent", "EventID"),
            ("DeviceProcessEvents", "ProcessCommandLine"),
            ("DeviceFileEvents", "FileName"),
            ("EmailEvents", "NetworkMessageId"),
            ("SigninLogs", "IPAddress"),
            ("AuditLogs", "ActivityDisplayName"),
        ):
            with self.subTest(table=table, field=field):
                self.assertTrue(KQLField.objects.filter(
                    table__table_name=table, field_name=field
                ).exists())
        counts = KQLTable.objects.count(), KQLField.objects.count()
        call_command("populate_kql_metadata")
        self.assertEqual(counts, (KQLTable.objects.count(), KQLField.objects.count()))

    def test_override_import_additive_and_validation_atomic(self):
        local = KQLTable.objects.create(table_name="LocalData")
        KQLField.objects.create(table=local, field_name="ExistingColumn")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "catalog.json"
            path.write_text(json.dumps({"LocalData": ["NewColumn", "NewColumn"], "CustomData": ["Value"]}))
            call_command("populate_kql_metadata", schema_file=str(path))
            self.assertEqual(set(local.fields.values_list("field_name", flat=True)),
                             {"ExistingColumn", "NewColumn"})
            self.assertTrue(KQLField.objects.filter(table__table_name="CustomData", field_name="Value").exists())
            path.write_text(json.dumps({"NotCreated": ["Valid"], "Invalid": ["x" * 101]}))
            with self.assertRaises(CommandError):
                call_command("populate_kql_metadata", schema_file=str(path))
            self.assertFalse(KQLTable.objects.filter(table_name="NotCreated").exists())
