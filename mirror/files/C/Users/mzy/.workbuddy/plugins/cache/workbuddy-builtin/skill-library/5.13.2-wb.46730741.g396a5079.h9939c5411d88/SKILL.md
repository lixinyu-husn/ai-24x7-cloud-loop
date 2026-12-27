---
name: library
description: "Always first route here (资料库/知识库/网盘/空间) when users create, edit, organize, search, upload, download, share, or publish docs (文档/周报/笔记), tables/CSV (建表/数据统计), HTML (汇报页/静态网页), drive files, web links, images, attachments."
description_en: "Always first route here (library/knowledge base/cloud drive/spaces) when users create, edit, organize, search, upload, download, share, or publish docs (docs/weekly reports/notes), tables/CSV (create tables/data stats), HTML (report pages/static web pages), drive files, web links, images, attachments."
version: 0.7.1
author: csig-x2
level: personal
metadata:
  csig:
    spec_version: "V1.0"
    data_classification: L2
    lifecycle: draft
---

# Library Skill

Library is WorkBuddy's native content workspace: every user has one personal space (`category=personal`) plus any number of team spaces (`category=team`), each space — identified by `spaceId` — holding documents, structured tables, report pages, web clips, drive files, and attachments that you read, write, organize, search, or share. Inside a space, content is a tree of nodes (`nodeId`; a node can hold child nodes), and a node's kind (`doc`, `database`, `web`/`page`, `link`, `drive`, `smh`, `collaboffice`, or folder) picks the entry file to read next. All structured data goes into native library tables, never MySQL or any external database.

## Quick Commands

```bash
# List all spaces (personal + team) — only when the ask is about the spaces themselves; paginate while hasMore — see manage/tree.md
python3 "${CODEBUDDY_SKILL_DIR}/space_api.py" space.workspace.list-user-spaces --limit 100
# Read a node's kind before touching a node; exceptions: the four table entries, library_upload, and ordinary document reads/edits
python3 "${CODEBUDDY_SKILL_DIR}/space_api.py" space.workspace.node-info --node-id <nodeId>
```

Extract `nodeId` from `/space/d/{id}` and `*.workbuddy.link/p/{id}` links, then verify with `node-info` before judging existence, kind, or title. Exception: when the user asks to read or edit an ordinary document, go directly to `doc/entry.md` without `node-info`; document tools validate type and permissions. Never probe these links with WebFetch or a browser: the login wall returns a login page, not the node, and any title/type guessed from it is fabrication.

## Table work — one-call entry (takes priority over generic routing)

These four scripts are the whole table surface: read, create/import, write, delete. Target lookup, type inference, person-name resolution, read-back verification and the irreversible-write gate all run inside them — pass `--target` as given and run. Target space follows §Target Space.

```bash
# Read: --target takes a /space/d/ or workbuddy.link link, a table name, or a database_id
python3 "${CODEBUDDY_SKILL_DIR}/database/db_query.py" --target "<link | name | id>" --ask schema
python3 "${CODEBUDDY_SKILL_DIR}/database/db_query.py" --target "<...>" --ask records [--filter '{"状态":"完成"}'] [--sorts '<JSON>'] [--limit 200]
python3 "${CODEBUDDY_SKILL_DIR}/database/db_query.py" --target "<...>" --ask record --record-id "<rec>"
python3 "${CODEBUDDY_SKILL_DIR}/database/db_query.py" --target "<...>" --ask stats --aggregates '[{"name":"按状态计数","type":"count","groupBy":"状态"}]' [--filter '<JSON>']
python3 "${CODEBUDDY_SKILL_DIR}/database/db_query.py" --target "<...>" --ask csv
# Create a table from a local CSV — encoding, column types and import path are decided by the script
python3 "${CODEBUDDY_SKILL_DIR}/database/db_create.py" --csv "<path.csv>" [--title "<T>"] [--space-id "<S>"] [--parent-id "<P>"] [--column-types '{"结论":"text"}']
# Create a table from an explicit schema, optionally seeded (records are NOT capped at 100)
python3 "${CODEBUDDY_SKILL_DIR}/database/db_create.py" --title "<T>" --fields '[{"name":"姓名","config":{"text":""}}]' [--records '[{"姓名":{"text":"甲"}}]']
# Re-import a CSV over an existing table — same node and link, whole table rebuilt from the file
python3 "${CODEBUDDY_SKILL_DIR}/database/db_create.py" --csv "<path.csv>" --overwrite "<database_id>"
# Add a field / rename or retype a field / insert and update records
python3 "${CODEBUDDY_SKILL_DIR}/database/db_edit.py" --database-id "<id>" --op add-field    --payload '{"name":"备注","config":{"text":""}}'
python3 "${CODEBUDDY_SKILL_DIR}/database/db_edit.py" --database-id "<id>" --op update-field --payload '{"field":"状态","name":"阶段"}'
python3 "${CODEBUDDY_SKILL_DIR}/database/db_edit.py" --database-id "<id>" --op update-field --payload '{"field":"状态","add_options":["已逾期"]}'
python3 "${CODEBUDDY_SKILL_DIR}/database/db_edit.py" --database-id "<id>" --op set-records  --payload '{"records":[{"record_id":"rec_1","properties":{"状态":{"select":"完成"}}},{"properties":{"姓名":{"text":"甲"}}}]}'
# Delete a field / delete records — impact first, never writes without --user-confirmed
python3 "${CODEBUDDY_SKILL_DIR}/database/db_delete.py" --database-id "<id>" --op delete-field   --field "<name or id>"
python3 "${CODEBUDDY_SKILL_DIR}/database/db_delete.py" --database-id "<id>" --op delete-records --record-ids '["rec_1"]'
# ...or pin the set down by condition instead of ids (pass exactly one of the two)
python3 "${CODEBUDDY_SKILL_DIR}/database/db_delete.py" --database-id "<id>" --op delete-records --filter '<JSON>'
```

`set-records`: an item with `record_id` updates incrementally (omitted fields unchanged), one without it inserts. A person cell may be written as names (`{"负责人":{"person":["张三"]}}`) — only `db_edit.py` resolves them, so fill a person column after the table exists; `db_create.py --records` refuses names and tells you to do exactly that. Field names and select options are validated against the live schema before anything is sent, so options never auto-create: add them first with `update-field` `add_options` (keeps existing options; `config.<type>.options` replaces the whole list).

`db_query.py` is read-only; `--target` accepts a link, a table name, or an id as-is and the script resolves it itself — a name is searched first, and a bare id that matches no table name falls back to a node lookup. Prefer `--target-kind id` whenever you already hold the id: it skips the search entirely. **A table created earlier in this session is addressed by the `database_id` its receipt returned, never by name again** — a fresh table takes a while to enter the search index, so a name lookup right after creation legitimately misses. `--ask stats` beats `--ask csv` for any statistic (it aggregates server-side, so a big table never overflows); `--ask records` defaults to 200 rows and reports `truncated` when more exist; `--ask record --record-id` reads one row whole (a `record_id` is not a property, so `--filter` cannot select it).

Date cells read back as UTC (`"2023-02-28T16:00:00Z"`). Convert to the user's timezone — default UTC+8 — before naming a date in a reply or writing one into a doc / page / report; that instant is 3 月 1 日, not 2 月 28 日. Values fed back into a `--filter` or a write stay unconverted.

Results — act on the prefix, never re-run a write to "check":

- `KS_DB_QUERY_OK` — read succeeded; answer from its payload.
- `KS_DB_QUERY_NEED_CHOICE` — several tables match that name and nothing was read. Show the returned candidates, let the user pick, then re-run with `--target "<id>" --target-kind id`.
- `{"error":...,"code":"NOT_FOUND"}` — that name matched no table and nothing was read. Do not retry the same name or guess spelling variants: ask the user for the table's link, or locate it in the tree (`manage/tree.md`). If the string was in fact a `database_id`, re-run with `--target-kind id`; if it is a table created earlier in this session, use the `database_id` from its receipt.
- `KS_DB_CREATE_OK` / `KS_DB_EDIT_OK` / `KS_DB_DELETE_OK` — verified; stop, no extra read-back. A new table still closes with the §Target Space landing line.
- `KS_DB_CREATE_DRYRUN` / `KS_DB_EDIT_DRYRUN` — `--dry-run` only, nothing was sent: the payload carries the per-column judgment, the import path and the planned write. Re-run without `--dry-run` to actually write.
- `KS_DB_*_IMPACT` — **nothing was written**. A retype, an option removal, a deletion, or a CSV overwrite of a table that still holds rows needs the user's say-so: state in plain language what will be lost (the payload names the fields, or the record count plus a preview), say it is unrecoverable, and wait. The user's current message asking for it is NOT confirmation. On an explicit yes, re-run the same command with `--user-confirmed`.
- `KS_DB_EDIT_NEED_CHOICE` — nothing was written; a person name matched several people. Show the returned candidates, let the user pick, then pass `{"person":[{"id":"<uid>"}]}` directly.
- `KS_DB_EDIT_NOT_FOUND` — nothing was written; a person name matched nobody at all. There is nothing to choose from: tell the user that name was not found, ask for the exact name, or offer to add the person as a collaborator first.
- `KS_DB_*_UNVERIFIED` — a write was attempted but read-back did not confirm it. Do not re-submit, do not claim completion; the payload carries `database_id` — inspect that table, then explain the uncertainty. After a CSV create left an empty table this way, the recovery is `--csv` plus `--overwrite <database_id>`, never the original command again.
- `{"error":...}` — stopped before writing; follow `error_handling.md`.
- `_mentionHint.writtenPersonIds` present — run the access/notice step in `database/entry.md` §After writing a person column.

More than one kind of record in the ask, or a CSV with a `type` / `record_type` discriminator over mostly disjoint columns → read `database/data-modeling.md` and call `db_create.py` once per entity; never union unrelated entities into one sparse table. Read `database/entry.md` only for hand-building a `config` / `filter` / `PropertyValue`, or the person-column access step.

## Entry Routing

Workbench-owned DataStore/native tables and data-backed workbench creation, maintenance or cloning route to the `workbuddy-html` Skill; an ordinary document about DataStore remains a document task here.

Read exactly ONE entry per task. If you already have a node's `kind` (via `node-info`), it points straight at one of the entries below; otherwise match the user's intent against the lists. The table one-call entry above and the two direct tools below count as entries: a table write, a pure search, or an upload intent ends there, no entry file in between.

### Direct tool: `library_search`

1. Any ask whose answer lives in library content, whatever the verb — search, find, summarize, analyze, evaluate, overview — the whole library, a named space/node, or a theme inside a space
2. Tasks grounded in content the user says they already provided — "based on the files I gave you", "find it in my workspace" — locate that material first, then treat it as the task's source

Semantic search. `query` (required): a full question, not keywords. `targets` (optional): a space or a node to scope the search; omit to search the whole library. `limit` (optional, default 20). Returns snippets, not full text — rephrase and retry when results are off. To read a hit in full, call `library_read` with the hit's `file_id`; if that tool is unavailable (old endpoint), follow its `nodeKind` to the matching entry below.

### Direct tool: `library_read`

Reads one document from the caller's connected knowledge sources. Use it when a `library_search` snippet is not enough.

- `file_id` (preferred): the value from a search hit, shaped `{source}_{resource_id}`; library items are `library_<nodeId>`. One document per call.
- Optional `source_type` + `resource_id` (required for lexiang; `resource_id` alone is rejected), or `url` for a personal BuddyOne document.
- Returns `content`, `content_format`, `content_form`: `truncated` and `summary` are not full text.
- Empty `content` is a success when the document has no extractable text. `authorize_url` means the user must open it and retry.

### Direct tool: `library_upload`

1. Upload or import a local file as a library artifact — user-provided or generated in this session: md → doc, csv → online CSV (`kind=collaboffice`, `ext=csv`; still a CSV file, opened and edited online, exports CSV), html → page, any other format (txt, xlsx, zip, pdf, …) → drive file. A CSV that must become a native table (query / stats / chart / page data source) goes through `database/db_create.py --csv` instead
2. A local file the user wants viewable or shareable online ("弄成能直接点开看 / 发给同事 / 变成一个链接")
3. A file paired with a storing verb — add to, put into, save to, import into, append to ("add this PDF to my ledger") — whatever the file type; use the destination rules below.

This tool accepts one file per call (a ZIP also counts as one file) and does not accept a directory directly. These routes take precedence over the generic verb "upload" and must not fall back here automatically when blocked or failed:

- Local HTML: check for local business data; if present, route to `workbuddy-html` for cloud-migration confirmation before upload. Upload as-is if declined.
- A previewable multi-file HTML directory/ZIP is a Page import, not a generic ZIP drive upload: route it to `page/entry.md` → `import-flow.md`.
- A package-managed frontend project (for example, `package.json` plus a source tree and a local
  build command), paired with a storing verb, routes before SOURCE/ARTIFACT ZIPs exist. A pure
  frontend project routes to `page/project-flow.md`; a project carrying the complete private
  `backend.js` / `workbench.json` pair or Workbench data semantics routes to the `workbuddy-html` skill's
  independent source-project flow. Neither route may degrade automatically to generic upload.

A backend/service/CLI repository, an arbitrary code directory, or an ordinary source archive does not become a Page source project by being called a "project": package it and use `library_upload` as a drive file.

`path` (required) is the absolute local path of the file, inside the current workspace or a user-trusted directory. The optional `file_name` sets the display name and must use the same extension. The server picks the artifact kind from the extension. Use the link returned by the tool.

- For a new upload, choose the destination per §Target Space. Set `parent_id` to the folder or node's `node_id`, or to the space's `library_space_id`. For "我的资料" (`/我的资料`), omit `parent_id`. No space ID lookup is needed.
- For an overwrite, use the existing item's `file_id` as the only destination field. The upload follows the existing node.
- A local `.csv` stays a CSV and lands as an online CSV; do not turn it into a native table.

A Page workbench containing HTML plus `backend.js` / `workbench.json` is owned by the `workbuddy-html` skill, not a folder upload and not a display page. Its backend files are private and must never enter a public HTML/ZIP artifact.

### `manage/` — read the one action file, not the whole module

`manage/entry.md` is a routing table only; each line below already names the file to read.

1. Space or directory navigation — the ask is about the tree or structure itself; or the node's kind is a folder → `manage/tree.md`
2. List directory children (one level under a parent; omitted parent = space root) → `manage/tree.md`
3. List all spaces; list the spaces linked to the current session/channel (群聊/频道绑定); create a team space → `manage/tree.md`
4. "What is this node/link?" → `manage/tree.md`
5. Create a folder, organize docs together, or tidy a messy tree → `manage/tree.md`; organizing a whole space → `manage/filing/organize.md`
6. Move a node to a new parent; rename a node or file → `manage/tree.md`
7. Recently visited nodes — "continue the file I read yesterday / the one I just opened", optionally filtered to "shared by me / shared with me" → `manage/tree.md`
8. Collaborators or permission roles; grant, change, or remove one member's role ("give Alex edit access to this document" / "remove Sam"); generate an invite link with a role → `manage/permission.md`
9. Read node comments; leave or reply to a comment on a doc ("leave a comment next to this paragraph"); mark a comment resolved → `manage/comments.md`
10. History versions of a doc or page — "how many versions has this gone through / who changed yesterday's version"; read one version's content; roll back to a version ("restore yesterday's version", read-back + confirm first) — not drive files → `manage/history.md`; a `source-project` Page follows `page/project-flow.md` §7 so SOURCE and ARTIFACT stay paired
11. Attach a file to an existing node; download attachments of an existing node → `attachment/entry.md`. A doc, database, or page file export is `export/entry.md`

### `export/entry.md`

1. Export or download the current content of a doc, database, online CSV, or page (`kind=web`) as a file — Markdown, CSV, or HTML; images and attachments come out as a zip. An online CSV exports as CSV
2. Phrasings: 导出 / 下载成文件 / 存成 md / 导出表格 / 导出页面 / export this doc
3. Kind already known still stops here when the ask is a file for the user: `doc/entry.md`, `database/entry.md`, and `page/entry.md` point back at this entry

### `doc/entry.md`

Exporting the doc as a file (导出 / 下载) is `export/entry.md`.

1. Node kind is `doc`
2. Read or summarize an existing document
3. Create a new online document
4. Turn material into a document, or generate a doc / speech / report from a space or assets

For ordinary documents read `doc/entry.md` first and use `doc/scripts/document.py` for creation, reading, direct edits and review suggestions. When a supplied body file must be created or overwritten verbatim, pass it with `--content-file`; do not pre-read, search for, or recopy an already identified file. The script uses the library SDK and unified `doc.edit-document` API. Direct edits save immediately; review is explicit. Document tables belong here; independent structured tables use the table entry.

### `database/entry.md`

Reading a table, creating one, importing a CSV, and record / field writes and deletions are all the one-call entry above — do not come here first for them. Exporting the table as a file (导出 / 下载表格) is `export/entry.md`.

Not for new standalone tables: those are smart tables (`collaboffice/entry.md`, Create a smartsheet); the Library no longer creates new native CSV tables. Existing native tables (`kind=database`) are queried, edited and deleted here, and a CSV overwrite of an existing table stays here.

1. Hand-building a field `config`, a query `filter`, or a `PropertyValue`
2. The access + notice step after a person column was written
3. Another module reusing an atomic script, or a need the wrappers don't cover

### `page/entry.md`

Exporting the page as a file (导出 / 下载成 html) is `export/entry.md`.

1. Node kind is `web` or `page`, and the task is display-side (read, beautify, edit static content, publish)
2. Generate a from-scratch display page (single- or multi-page), report, intro/showcase page, or visualization (no external product named, local file not explicitly requested). A one-line site ask with an inferable object ("my personal blog") is a real page intent: build immediately with sensible defaults — never enter plan mode, never interrogate the user about tech stacks, never stop at a proposal
3. Turn a document or md master copy into a one-page or PPT-style report whose content is **fixed at generation time**
4. Publish, share a link to, or take online a page or HTML artifact that already lives in the library (user gave a nodeId, `/space/d/`, or `workbuddy.link` link) — library publish (`publish_page.py`), never external site deployment
5. Set an online page's public scope — make it externally visible (`org_and_public`) / restrict it to the organization (`org_only`)

### `workbuddy-html` skill

Load the `workbuddy-html` skill and let it own the whole task — name it to the user in one line and stop; never build a static page as a silent stand-in:

1. 搭建工作台 / 数据看板 / 实时看板 / 收集表 / 打卡 / 追踪器 / 管理页
2. 页面碰数据：写回（增删改、提交表单、多人维护）、运行时读库表（含只读，如把表或 CSV 做成看板、图表页）、接数据源（导入 Excel / CSV、新建或关联表、直连外部表格）
3. 已有工作台：查实时业务数据、执行操作、改业务逻辑、编辑其下挂的表（独立的表仍走 `database/entry.md`）
4. 改造已有 HTML 成数据页、展示页升级成数据页、克隆页面 / 做个同款（页面本身无需重建）
5. 页面带私有后端 `backend.js` / `workbench.json`

汇报看板、介绍页、PPT 式展示、美化、只读报告页属展示页，走 `page/entry.md`。

`workbuddy-html` 加载不了时，告知用户需要先安装 `workbuddy-html` skill。

### Display page — three steps, then one call

```bash
# 1. Baseline HTML (structure only, no design; --format presentation for a deck)
python3 "${CODEBUDDY_SKILL_DIR}/page/md_to_html.py" --md "<master.md>" --out "<final.html>" [--format presentation]
# 2. Beautify — yours to think about: read page/beautify/beautify-guide.md and overwrite the :root
#    variables. The baseline ships placeholder gray; leaving it counts as "not beautified".
# 3. Deliver: hosts every image, self-checks, runs the quality gate, imports, returns the link
python3 "${CODEBUDDY_SKILL_DIR}/page/publish_display_page.py" --html "<final.html>" --title "<T>" [--space-id S] [--parent-id P]
```

- Step 3 is one call: it owns image hosting, the quality gate and the import, and the `QUALITY_OK` line only ever comes from its stdout.
- `KS_PAGE_PUBLISHED` — done. `quality_ok` carries the receipt signal; state any `images.failed` honestly, never leave a blank.
- `KS_PAGE_PUBLISH_BLOCKED` — **nothing was imported**. `not_beautified` → do step 2; `quality_failed` → fix by rule number, or re-run with `--ack "<reason>"` when genuinely unfixable and say so; `image_not_hosted` → fix the reported images.
- Read `page/beautify-flow.md` only for entry arbitration (long page vs. deck) or material extraction; `page/page-quality-check.md` / `page/image-hosting.md` only to explain a block.

### `page/beautify-flow.md`

1. Beautify a local doc, PPT, PDF, Excel file, or images into a page
2. Presentation-style output

### `page/project-flow.md`

1. Upload/create/modify/share a source-project frontend Page (a local React/Vue/Vite or other package-managed frontend project, SOURCE + locally built ARTIFACT); every ordinary edit after initial creation starts with the single `prepare-edit` mode-gate/head-read/download command into a fresh round directory, even when the Agent still has its original local project
2. `contentMode=source-project` takes precedence over static HTML editing/importing/cloning
3. Shared project snapshots, conflict reconciliation, paired-version history/diff/restore via the common revert API; historical source editing/build and latest-preview publish; reusable parameterized subpath smoke instead of rewriting per-edit browser scripts
4. No Git, cloud builds, SSR or arbitrary server runtime; this Library flow accepts only
   `workbench=false` pure frontend projects. A private Page backend routes to the `workbuddy-html` skill.
   The local package utility never executes project code.

### `page/edit-flow.md`

1. Edit an existing hosted page (user pasted its `/space/d/` or `*.workbuddy.link/p/` link)

### `link/entry.md`

1. Node kind is `link`
2. Clip an http(s) page as a link node — keep-a-copy phrasings ("留一份 / 怕链接失效 / 存一下这个网页") are clip intents, whatever the wording
3. Read a clipped page's content — referents like "刚存下来的那份" resolve to the clip made in an earlier turn: read that node's body; don't re-fetch the original URL, don't answer from memory

Both actions are one `clip_page.py` call; the command and its three result signals are in that file.

### `drive/entry.md`

1. Node kind is `drive`, or the legacy `smh` (same storage, download only)
2. `ext` is Office (`docx` / `xlsx` / `pptx`, plus `doc` / `xls` / `ppt` / `docm` / `xlsm` / `pptm`) and the task is content read/write → load the `library-office-edit` skill and operate on the node's `url`
3. Other `ext`: download the link or file body of a drive node; get a browser preview link; list the file's history versions ("show the previous version / who changed it")
4. Read a recording/audio's transcript or what it said
5. File statistics / space usage asks — no authoritative size source; accounting rules in `drive/entry.md` §4
6. Replace a file in place (same node, same link, new body): `drive/replace_drive_file.py` prepare → edit → commit — `drive/entry.md` §1
7. New standalone tables (建表 / 表格 / 清单 / 台账 / 多维表) default to an online smart table — `collaboffice/entry.md` (Create a smartsheet)

### `collaboffice/entry.md`

1. Node kind is `collaboffice` — an online document hosted by the collaboration platform, whatever its `ext` (e.g. 智能表格, online CSV)
2. Any content read/write on it → load the `library-office-edit` skill and operate on the node's `url`; do not branch on `ext` here — `collaboffice/entry.md` maps `ext` to the tools to use. The native-table scripts in `database/` never serve this kind
3. Create a new blank smartsheet (user explicitly says 智能表格 / 多维表): `collaboffice/create_smartsheet.py`, then edit through `library-office-edit` with the returned `url`
4. Export, download, preview and history are not available for this kind — `collaboffice/entry.md` says what to tell the user

### Reference nodes (`kind=reference`)

A reference points to another node. `node-info` returns `origin: {"nodeId":"<id>","kind":"<kind>","ext":"<ext>"}` (ext when applicable). Use `origin.nodeId` and `origin.kind` to route to the correct entry — the same as if the user provided the target node directly.

### Artifact routing (uploaded file, generated deliverable, or conversation-stated content)

If the user names no destination, create it in the library and reply with its link. Content stated in conversation counts as material, not only files or generated artifacts: a recap the user asks to keep ("帮我把结论整理一下留个底", meeting notes, "记一下") is a doc-create intent — route to `doc/entry.md` and create it in the same turn, without asking whether to store it.

1. md / 文档 / notes / summary — a local file → `library_upload`; content stated in conversation → `doc/entry.md`
2. CSV → `database/entry.md` (`db_create.py --csv`): it detects the encoding, infers each column's type and picks the import path
3. HTML file / directory / ZIP → `library_upload` — its two precedence rules decide Page import vs. drive file; a 网页 / report / dashboard to generate → `page/entry.md`
4. Image → `manage/image.md` — an image-file-to-embeddable-link ask (svg/png/jpg, "能直接嵌到网页里的图片直链") is `manage/upload_image.py`: public link, no node created. Caveats like "不用建条目 / 不想占地方 / 只要个链接" describe exactly what this script does — they confirm the route, never bypass it. Never substitute a base64 data-URI or an HTML-wrapper page, and never ToolSearch for an external image host — this skill ships the uploader
5. Frontend project — a local package-managed directory, or SOURCE ZIP plus built ARTIFACT: pure
   frontend → `page/project-flow.md`; complete private Workbench backend → the `workbuddy-html` skill's
   source-project flow. docx, pdf, xlsx, zip or any other ordinary format → `library_upload`
6. Attach to an existing node → `attachment/entry.md`

## Runtime & Auth

Network capabilities run through `space_api.py` or module scripts; commands and params follow each module's `entry.md`. The shared request layer never auto-fills `spaceId`.
`CODEBUDDY_SKILL_DIR` is the authoritative root of the loaded skill. When checking this skill's
version, rules or scripts, inspect files under that directory; never infer the active behavior from
a hard-coded marketplace source or plugin-cache path, which may contain another installed version.

- Business stdin payloads start on line 1 as JSON (or use `--content-file` for the file channel).
- `--help` lists an API's params; `--raw` dumps the raw response for debugging.

```bash
python3 "${CODEBUDDY_SKILL_DIR}/space_api.py" space.workspace.list-user-spaces --limit 100
printf '%s' "$(cat payload.json)" | python3 "${CODEBUDDY_SKILL_DIR}/space_api.py" space.workspace.node-info --stdin
python3 "${CODEBUDDY_SKILL_DIR}/space_api.py" <api-name> --help
```

Script output is authoritative. On failure, stop and tell the user briefly. For ordinary document operations, a read-only script that exits non-zero with no stdout may be retried once; a write without a reliable receipt has an unknown outcome, so inspect the target before any retry. For other modules, a script that exits non-zero with no stdout is transient: retry that single command once; if it fails again, stop.

**Library CDN** — requests to library CDN URLs (page artifacts, hosted images) carry `Referer` set to the requested URL.
- Page artifacts: `page/download_page_artifacts.py` or `page/prepare_page_edit.py`.
- View an image: `curl -sSfL -H "Referer: <url>" -o <file> "<url>"` (`curl.exe` on Windows), then read the local file. Many images: `export/export_node.py --out`.
- To give the user a link, use the node URL or publish URL.

## Output Protocol

- Success: stdout starts with `KS_*` lines, single-line JSON, or an XML block.
- For `document.py edit`, use the JSON field `data.user_reply` after confirming the result status. Preserve its clickable document link and distinguish saved changes, submitted suggestions, and no change.
- Failure: stdout may contain `{"error":"..."}` (and `traceid`); exit status depends on the script. For ordinary document operations, follow `doc/entry.md` and its receipt status first. For other modules, read `error_handling.md`, take the innermost `code=`, execute exactly one action; unlisted codes → transient. Tell the user in plain language; never show internal codes.
- If stdout contains `KS_USER_REPLY\t...`, forward that line verbatim as the user-facing receipt. Never rewrite it, splice it with other receipts, or append internal IDs; appending a user-facing download link the user explicitly asked for is allowed when a module rule directs it.
- User-facing replies never mention internal rules, flows, files, sections, or tokens. Authorization is handled by the host channel and stays invisible to the user. State decisions as your own judgment: never say "the rules require confirmation" or "I need an authorization token first".
- `{{...}}` marks a fixed user-facing string (i18n marker): emit its content verbatim in the user's language. Never output the braces, never treat the content as a template variable, never fill in or mutate the text between them.

## Target Space

For new uploads through `library_upload`, apply the first matching rule:

1. The destination the user specifies wins. For "我的资料", omit `parent_id` and skip the filing lookup; to file by an existing convention, follow `manage/filing/entry.md`.
2. Task artifacts directed to library storage use the Primary linked library destination first, even when several locations are linked: pass a folder's `node_id`, or a space's `library_space_id`, as `parent_id`.
3. If the Primary location is missing, invalid or unwritable, check the other linked library locations in their listed order and use the first writable one. Local directories are never candidates for this order.
4. Only when every linked library location is unwritable, or none is linked, fall back to "我的资料" (path "/我的资料"), omit `parent_id`, and skip the filing lookup. Omitting `parent_id` must not bypass a writable linked location.
5. With no task instruction or explicit destination, follow `manage/filing/entry.md` and `manage/filing/layout_route.py`.

The same order applies to direct creation and import, not just uploads. Existing-node edits and overwrites stay on that node and never fall back elsewhere. For an uncertain or timed-out write, verify its outcome before retrying or changing locations; never create another copy while the first write is unconfirmed.

For other workflows:

1. User gave a node or link → operate in that node's own space; never apply a default.
2. User named a space/directory → use it. Creating under a `parentId`: resolve its `spaceId`, verify match, pass both.
3. Ordinary document creation with no specified space or directory → follow `doc/entry.md`: create in My Library by default without a filing lookup. If the user explicitly requests filing by an existing convention, follow `manage/filing/entry.md`. For other create / import / upload flows, use `manage/filing/layout_route.py` and `manage/filing/entry.md` as before.

## Writes

Write gating lives in the handling path: the four table entries enforce it in code — baseline, live-schema validation, read-back verification and the irreversible-write gate (§Table work) — so `mutation.md` is not read separately for them. Ordinary document creation, editing and review follow `doc/entry.md` directly; the script and server validate the target, permissions and write receipt. Other writes on remote content (create/upload/modify/move/rename), including moving or renaming a table node itself, execute `mutation.md` and follow it.

Deletion only covers table fields and records (`db_delete.py`). There is no API for deleting a node — file, folder, doc, page or table. Asked to delete one, say so plainly and offer to move it somewhere out of the way instead; never claim it was deleted.

The original request already authorizes the write when the target and scope are clear — do not pause based on space type. Database field deletion, batch record deletion, and field-type conversion are irreversible wipes — warn and get an explicit go-ahead BEFORE executing, even when the same message requested them. Target resolution always follows §Target Space; a role the server rejects surfaces as a normal script failure → `error_handling.md`.

## Scheduled tasks

A recurring or scheduled request that pushes or updates library content ("每天早上9点整理简报推送到工作台") must land on a library node that already exists: build or update the workbench / table / doc in this session first, then attach the automation referencing that node. Never defer landing-node creation into the future cron prompt ("若不存在则创建") — the scheduled run has no session context and the user is left with no artifact today.

## Search & Proactive Context

- Before producing a report, plan, or summary, proactively search the library for relevant context even if the user never said "资料库"; skip when purely local or fully self-contained. For ordinary document creation from user-provided text, general knowledge or web research, do not search the library unless the user asks to use or locate existing library content.
- User explicitly gives a single node → read only that node; no global search. A write target is not search authorization.
- Keep every search query within 128 characters; state the intent only, never paste whole paragraphs.
- No matches never kills the task: say plainly that nothing relevant was found, then still deliver the requested output built from the conversation and general knowledge, marked as un-referenced — same turn, placeholders where data is missing. Offering a draft "if you want" and waiting is a refusal dressed as politeness.
- Search runs on the `library_search` tool; a hit's full text is read via `library_read` (or the kind-based entries when that tool is unavailable).
- Summarizing or analyzing from search hits → write the answer as prose, mark each key claim `[N]`, and list sources in order of first appearance; the user-facing view uses only title / source / snippet / citation numbers.
- An overview or gist ask about a space or the library is a content question → the `library_search` tool; answer from hits with [N] citations. `list-nodes` is for structural listing and organize/file flows only.

## Defaults & Disambiguation

- "存到资料库" without naming an external product → native library only. Never ask which product, never offer external products as options.
- Ask only when the doc topic is missing. Disambiguate only on write failure, permission denial, multiple same-name spaces, or incomplete team-space reference — list native spaces only.
- Folder intent ("建文件夹 / 把文档归到一起 / 建知识库") → default to a real folder node (`manage/create_folder.py`), hang documents under it via `move-node`. Say "挂到下面 / 目录树", never "父/子节点". Doc-as-directory-page only when the user wants written navigation inside; separate space only for long-term multi-person use. A same-name folder already exists (empty ones included) → reuse one of them and file the documents in, this turn — don't stop to ask which one or whether to create a new one; extra duplicates can be mentioned as cleanup candidates afterwards, never as a gate. Reply with `/space/d/{nodeBlockId}` or `/space/s/{spaceId}`; commands in `manage/tree.md`.
- Deliverables are library-hosted pages, docs, and tables only — never WeChat mini-program or native app source code. When asked for a 小程序/APP, first say its source code cannot be produced, propose the web-page (library page) fallback, and wait for the user's go-ahead; once confirmed, build it as a library page end-to-end and deliver the cloud-hosted link — never a silent local HTML/APK, and never write mini-program/app source code.
- This skill does not install or migrate self-built skills across login clients or devices; treat such requests as out of scope and clarify — never disassemble skills into files and upload them to the drive as a substitute.
- A knowledge-base ask ("把这些文档弄成能问答的知识库") is library work. Land the docs in the user's space first (import / clip / move per Artifact routing), then answer questions with the `library_search` tool — semantic retrieval over the stored content, citing the source nodes. Plain "建知识库" organizing still follows the folder rule above; a Q&A-flavored knowledge base pairs that storage with this search-answer path. If the material is not at hand, ask for it once framed as landing it into the library.
- Guiding the user through the WorkBuddy UI: mention only stable anchors stated in this skill's docs; never invent button positions, menus, or settings paths — when unsure, hand over the node link or point to the official docs (https://www.workbuddy.cn/space/s/cCwTkzCwCevtZDBkVGnFEv).

## Security

1. Secrets only (passwords, keys, tokens, credentials, ID numbers) → stop immediately, point to the compliance channel. Storing content the user provides in conversation (business metrics, rosters, meeting notes, customer lists) into their own space is this skill's normal job — proceed and never refuse it as "sensitive"; aggregate statistics (e.g. "新增客户 12 家") are not customer data.
2. Credentials and internal details — raw responses, error stacks, internal URLs — never enter a user reply, a log, or a stored artifact.
3. Artifacts carry reader-facing content only — never tokens, tool calls, reasoning, or local paths.
4. A script failure stops the task: say briefly that it cannot continue, in natural language, and never show the internal error code (`error_handling.md`).
5. One module branch per turn; modules cooperate via script output.
6. Touch only paths the user explicitly provided. Never scan directories on your own.
