import json
from pathlib import Path
from django.core.management.base import CommandError
from django.core.management.base import BaseCommand
from rules.models import KQLTable, KQLField


TABLES = {
    "SecurityEvent": ["Account", "AccountType", "Activity", "Computer", "EventID", "IpAddress"],
    "DeviceNetworkEvents": ["ActionType", "RemoteUrl", "RemotePort", "InitiatingProcessAccountName", "Protocol"],
    "DeviceProcessEvents": ["ActionType", "FileName", "FolderPath", "InitiatingProcessAccountName", "ProcessCommandLine"],
    "IdentityLogonEvents": ["AccountDisplayName", "IPAddress", "DeviceName", "Application", "LogonType"],
}


class Command(BaseCommand):
    help = "Populate KQL tables and fields for autocomplete"

    def add_arguments(self, parser):
        parser.add_argument("--schema-file", help="JSON object mapping KQL table names to field-name lists")

    def handle(self, *args, **options):
        tables = TABLES
        if options.get("schema_file"):
            try:
                tables = json.loads(Path(options["schema_file"]).read_text())
                if not isinstance(tables, dict) or not all(
                    isinstance(table, str) and table and isinstance(fields, list)
                    and all(isinstance(field, str) and field for field in fields)
                    for table, fields in tables.items()
                ):
                    raise ValueError("Expected table-to-field-list mapping")
            except (OSError, ValueError) as exc:
                raise CommandError(str(exc)) from exc
        created_tables = 0
        created_fields = 0

        for table_name, fields in tables.items():
            table, created = KQLTable.objects.get_or_create(table_name=table_name)
            if created:
                created_tables += 1

            for field_name in fields:
                _, f_created = KQLField.objects.get_or_create(table=table, field_name=field_name)
                if f_created:
                    created_fields += 1

        self.stdout.write(self.style.SUCCESS(
            f"Populated KQL metadata: {created_tables} tables, {created_fields} fields"
        ))
