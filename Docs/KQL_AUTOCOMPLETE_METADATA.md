# KQL autocomplete metadata

The bundled `backend/rules/data/kql_microsoft_schema.json` is an offline
catalog of 23 real Microsoft Defender XDR and Azure Monitor / Sentinel tables
and 1194 table-column identifiers, extracted from the column tables in these
official Microsoft Learn references on 2026-12-23. This is a curated snapshot,
not a complete or tenant-specific live schema. Column and table identifiers
are factual interface names; descriptions and tutorial content are not included.

- Defender XDR table list: https://learn.microsoft.com/en-us/defender-xdr/advanced-hunting-schema-tables
- Each listed XDR table is documented at
  `https://learn.microsoft.com/en-us/defender-xdr/advanced-hunting-<lowercase-table-name>-table`.
- Azure Monitor table reference: https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/
- Each Azure Monitor table is documented at
  `https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/<lowercase-table-name>`.

On backend startup, after migrations, HEFAISTOS seeds this catalog
idempotently, without downloading anything. Existing local table/field entries
are retained. The management command can also import a JSON catalog from an
administrator's actual workspace schema, for example:

    python manage.py populate_kql_metadata --schema-file /app/custom-kql-schema.json

The file is a JSON object mapping table names to arrays of field names. To use
a custom schema on startup, mount the JSON into the backend container and set
`KQL_SCHEMA_FILE` to its path. Custom import is additive, not an instruction to
delete previously imported entries. The API's data-source selector uses field
mappings when available.

