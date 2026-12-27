---
name: workbuddy-html
description: "Always use for data-backed HTML (关联表格/接外部数据源/导入CSV或Excel/数据云端存储), DataStore (原生表), workbenches (工作台), 看板, 收集表, trackers and clones (一键做同款). Also for source + private backend, business Tools, live documents or connector authorization. Clone links: workbuddy.link or /space/d/."
description_en: "Always use for data-backed HTML (linked tables, external data sources), DataStore, workbenches, live dashboards, forms, trackers and clones. Also for source + private backend, CSV imports, business Tools, live documents or connector authorization. Clone links: workbuddy.link or /space/d/."
version: 0.2.0
author: csig-x2
level: personal
metadata:
  csig:
    spec_version: "V1.0"
    data_classification: L2
    lifecycle: draft
---

# workbuddy-html

Resolve each `scripts/` path against the literal **Base directory for this skill** printed by the Skill tool. Invoke `python3 "<absolute base>/scripts/<entry>.py"`; the shell does not export a skill-directory variable. For live external connections, apply [Data-source routing](references/backend/runtime-contract.md#9-account-connections-ctxconnectors) before choosing a create/edit spec. When the request supplies the parameters in its row, invoke that Python entry directly. For new or substantially rewritten HTML, read [Before writing HTML](references/tasks/create.md#3-before-writing-html) before generating files. Ordinary edits use the existing Page baseline. In create and apply specs, `frontend` is an absolute HTML file or directory path, and `entry_html` is relative to that package. Follow other references only to resolve a missing parameter or an unsupported shape.

**DataStore rollout.** If the requested scope is known to be outside the DataStore rollout, skip DataStore calls and use a library CSV for new storage. On the first DataStore `56190` / `not_enabled` result, including in a partial receipt, stop all DataStore calls for the rest of the task and follow [recovery](references/error-handling.md) for the CSV fallback.

| Object and action | Entry and parameters | Reference when needed |
| --- | --- | --- |
| New data page or workbench | `scripts/workbench_create.py --stdin` or `--spec FILE`: `title, frontend, backend?, data_tables?, entities?, data_sources?, roles?, space_id?, parent_id?`. Native: `{key,definition,seed?}` with private `"dt:<key>"`; CSV keeps `{key,properties,records?}` / `"db:<key>"`. | [Create](references/tasks/create.md) |
| Upgrade local HTML or an existing Page | Same create entry, with `source:{html}` or `source:{node_id,base_version}` and the updated frontend. `--inspect LINK` supplies the hosted baseline. | [Upgrade](references/tasks/create.md) |
| Clone a Page | `scripts/workbench_create.py --inspect-clone LINK` returns `source.base_version`, registered native `clone_tables` and native `private` evidence. With `clone_tables:[]`, follow the CSV/static path. | [Clone](references/tasks/clone.md) |
| Reuse a static or CSV reference frontend for a new workbench | Use `workbench_create.py --inspect LINK` for the complete HTML package. Keep the visual tokens, rendering engine and original page specification (SPEC). Change the data adapter and access controls for the new workbench, submit the package as `frontend`, and verify it against the reference. | [Reuse a reference frontend](references/tasks/clone.md#reuse-a-static-or-csv-reference-frontend) |
| Create, edit, inspect, compare or restore a source-project Workbench | `scripts/page/source_project.py`; Workbench owns SOURCE + ARTIFACT + private `backend.js` / `workbench.json` end to end. Use only when `workbench=true`; a pure frontend `workbench=false` source project belongs to Library. | [Source project](references/source-project.md) |
| Unlink a CSV table, preserving table and records | `scripts/workbench_edit.py unlink --node-id PAGE_LINK_OR_ID --database-id TABLE_LINK_OR_ID`. Both parameters accept a `/space/d/` URL or a raw node ID; normalization is internal. Reads the complete versioned frontend and private backend, refuses live references, unlinks and verifies. Returns `KS_WORKBENCH_UNLINKED {verified:true,url,table_preserved,records_unchanged,tree_unchanged}` as the terminal result. | All required parameters and the result contract are in this row. |
| Edit source, connections or business roles | `scripts/workbench_edit.py apply --stdin`: `node_id, target:frontend/backend/data/both, base_version?, frontend?, backend?, data_tables?, data_sources?, roles?`. Source shapes: `{type:existing/unlink,id}`, `{type:create,key,properties}`, `{type:csv,key,path,encoding?}`, `{type:xlsx,key,path,sheet}`. | [Edit](references/tasks/edit.md) · [Raw records and fields](references/tasks/data.md) |
| Native table maintenance or import/export | `scripts/datatable/datatable.py --action ACTION --page-id PAGE [--data-table-id TABLE] [--body-file FILE]`; formal actions and two exchange compositions are in the reference. | [DataTable](references/datatable.md) |
| Publish, unpublish or set visibility | `scripts/workbench_publish.py --node-id ID --action ACTION`; actions: `publish`, `unpublish`, `set_scope`. Audience for publish or set_scope: `--scope org_only` or `org_and_public`. | Generic Page publication can also use `library`. |
| Business Tool or current role | `scripts/workbench_call.py call --page-id ID --mode MODE --name TOOL --arguments JSON`. `discover` for unknown tools, `context` for caller membership. `access` for roles + available operations. Modes: `latest` (editing), `published` (default). | [Tool discovery and error details](references/tasks/call.md) only for unknown names, pagination or errors. |
| Connect Tencent Docs or Lexiang, or share/revoke a shared-account authorization | No single aggregate script. Follow [Account connections](references/backend/runtime-contract.md#9-account-connections-ctxconnectors): confirm access in the user's words, then `scripts/runtime/space_api.py` for the support list and delegation, `scripts/page/page_database_relation.py` for the Page link. | [Account connections](references/backend/runtime-contract.md#9-account-connections-ctxconnectors) |

A short create request with a clear business object (e.g. “帮我做个库存工作台”) is enough to build in this turn using the minimum useful fields. Ask only when the business object or a consequential choice such as unresolved roles or source mapping is missing.

Honor explicit sources and storage choices. When linking an existing library CSV or online table to HTML, keep the original table as the source. Default new owned data and local CSV/Excel imports to library CSV. For a live non-table external source, follow [Data-source routing](references/backend/runtime-contract.md#9-account-connections-ctxconnectors). Compatible cloud MCP connections use DataStore as the intermediate layer. Use DataStore also for explicit native tables and non-table imports from local-CLI-only connectors. Clones keep source storage types. Collected copies record collection time; refresh/sync/write-back require explicit scope. [DataTable](references/datatable.md) owns native specs, runtime, exchange, recovery and SOURCE-project handoff.

Standalone tables, read-only display/report dashboards (汇报看板 / 展示看板) whose content comes from a document or supplied material, ordinary documents about DataStore, pure frontend SOURCE projects without private Workbench backend, and name-only Page searches → `library`. A source project carrying the complete private `backend.js` / `workbench.json` pair or native Workbench data semantics stays here and MUST use this skill's own source-project entry; never call Library's source-project script. A page that reads a library table or a live external source at runtime stays here, including read-only dashboards.
Ambiguous write target or scope → [mutations](references/mutation.md). Unrecognized receipt → [runtime](references/runtime.md). Failed or partial result → [recovery](references/error-handling.md).
