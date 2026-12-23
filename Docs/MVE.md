# Machina Velocity Engine (MVE)

Use MVE to author the final detection specification. Collect and evaluate telemetry separately; MVE does not execute experiments or establish detection performance.

## Author and generate

1. Define the behavior and counted action. Identify the event source, actor or correlation key, target, time field, and grouping keys used by your detection.
2. Select the feature and define its calculation in a FEATURE node. Set the intended comparison and threshold in a DECISION node. For example, document distinct targets per actor in a named rolling window, rather than only selecting `distinct_targets`. To update a formula or threshold, select the node and choose **Edit selected node**.
3. Set the time window and chain span in their indicated units. A total chain span is not an inter-step gap. The optional envelope, when supplied, must be a valid duration longer than the detection window. Edit or clear the optional nested total span and inter-step gap under Time / Window Logic; the total spans must agree. Check legacy timing values before generating or exporting.
4. Save and reload the draft. Generate a candidate for the target rule language. The generation prompt includes the authored detection specification; verify the output clause by clause. Some targets cannot represent the same conditions: Elastic EQL can express ordered event sequences but does not implement a rolling distinct-target threshold across events. Do not treat a shorter sequence rule as equivalent to that combined detection.
5. Test the candidate outside MVE using positive, benign and timing-boundary cases on the target platform. The **ADVOPS corpus overlap** indicator describes a match in the reference corpus, not a working or tested rule. Corpus overlap no longer automatically advances the lifecycle to VALIDATED or raises export severity. Existing drafts from older versions may carry the legacy VALIDATED label; verify them against real telemetry. Saving a candidate to Rule Hub is not Git publication or SIEM deployment.

## Preview and export VelocityDetection YAML

Open the export dialog and choose **Preview (no changes)** to inspect the YAML without changing the draft status. A preview copy can be downloaded separately. **Final export** actions mark the draft `EXPORTED` and lock changes to its detection content.

Appending to a Workbench requires an authored target in DEVELOPMENT or TUNING; review it before deployment.

OpenTIDE `VelocityDetection` export supports linear EVENT/RULE chains that fit its layout. If the current exporter cannot carry your authored configuration, it explains why instead of silently dropping it. Preview/export is separate from candidate rule generation. In particular, a FEATURE or DECISION node can be used to author a candidate rule and still be unsupported in this YAML format. Use the reviewed target-rule handoff rather than removing necessary conditions to make an export pass.
