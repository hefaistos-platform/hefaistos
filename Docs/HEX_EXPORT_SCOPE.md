# HEX v2 export scope

HEX preserves workbench maturity and data-source names. Import resolves these
names in the receiving organization; missing catalog entries are not created.
Node type and description are preserved where present. Validation status reflects
the exporting CI state for reference only; importing a file does not establish
that CI ran or passed in the receiving installation. Test environments are
recorded in individual test runs, not a separate workbench-level field.
