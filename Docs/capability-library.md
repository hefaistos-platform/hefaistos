# Capability Library

## Overview

The **Capability Library** is a dedicated workspace for managing **Capability Abstraction** items in HEFAISTOS.

It is designed to provide a larger, more effective management experience than Workbench detail while preserving existing Workbench behavior.

## Why this page exists

Before this addition, capability abstraction work was primarily handled via existing flows (including Add Capability Abstraction and Workbench contexts). The Capability Library introduces a focused place to:

- discover capability abstraction items quickly,
- create and edit them with the same core inputs,
- review status and ownership more efficiently,
- prepare for broader lifecycle/governance workflows.

## Scope and compatibility

### What stays the same

- The **core Capability Abstraction input model** remains aligned with the existing **Add Capability Abstraction** form.
- Existing **Workbench detail behavior remains unchanged**.
- Existing payload contracts are preserved (no intentional breaking API changes).

### What is new

- A dedicated **Capability Library** page/route.
- Navigation entry to access this page.
- A catalog-style management surface for Capability Abstraction items.

## Capability Library: expected content

Depending on role and permissions, users can work with:

- Search for capability abstraction items.
- List/table view of capabilities (for example: name, ID, owner, status, last update).
- Create flow using existing Capability Abstraction inputs.
- Edit flow using the same schema/validation patterns.
- Status/lifecycle visibility using existing state/status fields.
- Optional "used by"/impact hints where currently available.

## Relationship to Workbench

Workbench remains the execution/use context.

Capability Library is the authoring/management context.

A Maieutic session can also use the library: in its design step you may pick entries for the chosen
technique and a focus layer. They are attached to the Workbench created from the session, exactly as if you
had selected them there. See [README_MAIEUTIC.md](README_MAIEUTIC.md).

If available in your UI build, Workbench may expose a non-invasive **Open in Capability Library** action for advanced capability maintenance.

## User workflow (recommended)

1. Open **Capability Library** from main navigation.
2. Search/filter to find a capability abstraction item.
3. Open item details for update.
4. Edit using the existing Capability Abstraction inputs.
5. Save and validate.
6. Continue using the capability in Workbench as before.

## Instance sharing

In **Configuration → Instance Sharing**, select **Capability Abstraction Library**
as the scope for an inbound API key or a remote peer. **All** includes this library.

Only administrators can set an entry to Reviewed or Approved. Analyst changes to entry content or sharing settings reset the entry to Draft.

To share an entry, edit it in Capability Library, set its review status to
**Approved**, and enable **Allow remote pull**. Both conditions are required, and the entry must fit the key’s Required TLP
Classification maximum.
Sharing exports only entries belonging to the organization; shared baseline
entries are excluded. The key's optional tag filter applies to Workbench and Rules.

Pulled entries become custom entries in the receiving organization's library.
The matching ATT&CK technique must already exist locally. Repeated pulls update
entries matching the technique, abstraction layer, and component/artifact name
(ignoring case and repeated whitespace). New imported entries have remote pull
disabled until explicitly enabled locally.

## TLP classification

Create/edit forms in Capability Library and Workbench include a TLP dropdown.
New and migrated existing entries default to **AMBER+STRICT**. Select any of the
six supported values, including purple TLP:UNCLEAR from [tlp-unclear.org](https://tlp-unclear.org/).
The Library table, capability cards, and details display the classification.
Edits follow existing permissions and increment the entry version.

Exports/imports preserve TLP. Older payloads without TLP retain existing local
values and use AMBER+STRICT for new entries. A GREEN sharing maximum excludes
the default AMBER+STRICT entries. See [Instance Sharing TLP](instance-sharing-tlp.md)
for the maximum matrix, combined filtering, diagnostics, and migrations.

## Notes for maintainers

- Keep Capability Library and Add Capability Abstraction aligned on schema/validation.
- Prefer additive changes to avoid regressions in existing Workbench flows.
- If lifecycle/versioning is expanded in future, avoid introducing incompatible contracts.

## Future enhancements (non-blocking)

- richer dependency/impact mapping,
- explicit draft/publish/deprecate lifecycle controls,
- bulk operations and saved views,
- stronger governance/audit surfaces.
