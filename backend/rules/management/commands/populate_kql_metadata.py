"""Populate a local, offline KQL autocomplete catalog."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from rules.models import KQLTable, KQLField


DEFAULT_SCHEMA = Path(__file__).resolve().parents[2] / "data" / "kql_microsoft_schema.json"


def load_schema(path):
    try:
        tables = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(tables, dict) or not all(
            isinstance(table, str) and 0 < len(table) <= 100
            and isinstance(fields, list)
            and all(isinstance(field, str) and 0 < len(field) <= 100 for field in fields)
            for table, fields in tables.items()
        ):
            raise ValueError("Expected table-to-field-list mapping with names of at most 100 characters")
        return tables
    except (OSError, ValueError) as exc:
        raise CommandError(str(exc)) from exc


class Command(BaseCommand):
    help = "Populate KQL tables and fields for autocomplete (offline Microsoft catalog by default)"

    def add_arguments(self, parser):
        parser.add_argument("--schema-file", help="JSON object mapping KQL table names to field-name lists")

    @transaction.atomic
    def handle(self, *args, **options):
        tables = load_schema(options.get("schema_file") or DEFAULT_SCHEMA)
        created_tables = 0
        created_fields = 0
        for table_name, fields in tables.items():
            table, created = KQLTable.objects.get_or_create(table_name=table_name)
            created_tables += int(created)
            existing = set(table.fields.values_list("field_name", flat=True))
            missing = sorted(set(fields) - existing)
            KQLField.objects.bulk_create(
                [KQLField(table=table, field_name=name) for name in missing],
                ignore_conflicts=True,
            )
            created_fields += len(missing)

        self.stdout.write(self.style.SUCCESS(
            f"Populated KQL metadata: {created_tables} tables, {created_fields} new field candidates"
        ))
