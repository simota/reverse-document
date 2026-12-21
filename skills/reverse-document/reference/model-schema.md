# Model schema

**Read when:** MAP and RESTORE for screens, tables, state machines, features,
permissions, flows, APIs, events, jobs and the system's surroundings; writing a
model fragment; or fixing a `MISS` line that names an `A-`, `E-`, `K-`, `V-`,
`T-`, `M-`, `W-`, `F-`, `P-`, `Q-`, `N-`, `B-` or `J-` id.

The model is the part of the ledger the diagrams, the seven generated documents
(`reference/documents.md` §The set) and `report.html` are generated from. It is merged with the
same fragments as the rest of the ledger (`reference/ledger-schema.md`). Every
element carries `tags`: ids of claims, conflicts or gaps. A box or an arrow is
a sentence in another form, so it needs evidence like one.

## Arrays

| Array | Id | Fields | Drawn as |
|---|---|---|---|
| `actors` | `A-NNN` | `name`, `kind` (`person` or `external`), `interaction` (what passes between it and the system), `direction` (`in`, `out` or `both`; default `in` for a person, `out` for an external system), `tags` | Context diagram |
| `entities` | `E-NNN` | `name` (the table), `label` (its domain name), `description`, `ref` (`path:line` that defines it), `columns`, `tags`, `covers` | ER diagram, DB design document |
| `entities[].columns[]` | by `name` | `name`, `type`, `nullable`, `key` (`PK`, `FK`, `UK`, comma-separated), `default`, `constraint`, `ref` (`path:line` that defines it), `field` (the ORM attribute when it differs: `customer` for `customer_id`), `implicit` (an ORM-added column; `ref` then points at the table's definition), `meaning`, `tags` | ER rows, column table |
| `relations` | `K-NNN` | `from` (the entity holding the reference), `to`, `kind` (`many-to-one`, `one-to-one`, `one-to-many`, `many-to-many`, read from `from` to `to`), `via` (the column in `from`), `label`, `ref`, `tags` | ER lines with crow's-foot ends |
| `screens` | `V-NNN` | `name`, `route`, `purpose`, `sources` (source ids of the UI files), `items`, `image` (optional, `screens/<file>.png` or `.jpg` in the output folder, captured from the running application), `tags`, `covers` | Screen transition diagram, screen specification |
| `screens[].items[]` | by `name` | `name`, `kind` (`display`, `input`, `action`, `message`), `spec` (format, required, limits, the rule it applies), `tags` | Item table |
| `transitions` | `T-NNN` | `from` (a screen id, or `null` for an entry point), `to`, `trigger` (what the user does), `condition`, `tags` | Arrows between screens |
| `machines` | `M-NNN` | `name`, `entity` (an entity id or `null`), `states` (`name`, `label`, `tags`), `transitions` (`from`, `to`, `event`, `tags`; `[*]` for the start or the end) | State diagram, state tables in the DB design document |
| `charts` | `W-NNN` | `name`, `description`, `steps` (`name`, `label`, `kind`: `start`, `step`, `decision` or `end`, `tags`), `links` (`from`, `to` step names, `label` for the condition a decision's link follows, `tags`) | Decision flow (flowchart) with its step and link tables in the processing flows |
| `features` | `F-NNN` | `name`, `label` (the requirement number, `FR-01`), `description`, `screens`, `endpoints`, `sequences` (ids), `crud` (`{"E-001": "CRU"}`), `tags` | Feature list, CRUD matrix, traceability matrix (tests come from the test sources of its claims) |
| `permissions` | `P-NNN` | `role` (a person actor), `target` (a feature, screen or endpoint id), `access` (`allow`, `deny`, `conditional` with `condition`), `tags` | Permission matrix; a cell with no entry reads "not recorded" |
| `sequences` | `Q-NNN` | `name`, `description`, `participants` (names), `steps` (`from`, `to`, `message`, `kind`: `call`, `return` or `async`, `tags`) | Sequence diagram and step table in `flows` |
| `endpoints` | `N-NNN` | `method`, `path`, `summary`, `auth`, `request` (`name`, `in`: path, query, header, body or cookie, `type`, `required`, `description`), `responses` (`status`, `meaning`, optional `content` and `body`), `ref` (its line names the path), `tags`, `covers` | API specification |
| `events` | `B-NNN` | `name`, `direction` (`publish` or `consume`), `channel`, `description`, `producer`, `consumer`, `payload` (`name`, `type`, `description`), `ref` (its line names the event), `tags`, `covers` | Event specification |
| `jobs` | `J-NNN` | `name`, `schedule` or `trigger`, `purpose`, `inputs`, `outputs`, `on_failure`, `ref` (its line names the job), `tags`, `covers` | Batch and job design |

Use JSON booleans (`true` or `false`) for column `nullable` and `implicit`,
and endpoint request `required`. Strings such as `"false"`, numbers and
containers are rejected by merge, render and check. Omitted values and `null`
remain accepted with their existing defaults: `no` for nullable, `optional`
for required, and ordinary column-location checks for implicit.

## Response bodies

`responses[].content` maps media types to documented bodies. Swagger 2 uses the
operation's `produces` list, falling back to the document's list when the
operation omits it. Swagger 2 schemas without a declared media type use
`responses[].body` with the same body fields. A response with only `status`
and `meaning` remains valid.

A body can have these fields.

- `schema` holds the response schema as a JSON object or boolean. Keep
  constraints and composition keywords such as `oneOf` as part of the schema.
  OpenAPI 3.2 streaming media can also declare `itemSchema`. A declared
  media type may omit both.
- `references` maps resolved locations to their schema objects or booleans.
  Pointers in the entry document are written as `#/...`. A definition in
  another file uses a URI-encoded repository path and a fragment, such as
  `shared/order.json#/properties/total`. An empty fragment denotes the whole
  referenced document. Recursive references stay as pointers.
- `schema_document` records the repository-relative file containing a response
  schema or streaming item schema when that file differs from the entry
  document. Interpret the root schema's relative references from that file.
  References inside definitions use the file identified by their own key.
- `unresolved` lists references that require review. The extractor warns and
  retains the response when a schema reference cannot be resolved, including
  untracked or missing files, network URLs, and references whose resolution
  depends on a schema identifier that changes the scope. When a reference
  from another file is unresolved, its entry identifies the referring file.
- `unresolved_ref` records an unresolved Response or Media Type Object
  reference. A Response Object reference is recorded at the response level,
  with its original status.
- `exact_numbers` maps pointers relative to the body to exact decimal
  literals. The corresponding values in the schema or referenced definitions
  are stored as strings when a floating-point round trip would alter them.

```json
{
  "status": "200",
  "meaning": "Invoice returned",
  "content": {
    "application/json": {
      "schema": {"$ref": "#/components/schemas/Invoice"},
      "references": {
        "#/components/schemas/Invoice": {
          "type": "object",
          "required": ["total"],
          "properties": {"total": {"type": "number", "minimum": 0}}
        }
      }
    }
  }
}
```

The generated API chapter shows the schema, its referenced definitions and
unresolved references for each response. `compare.py` reports changes in
those fields even if the HTTP status and description stay the same. The gate
checks the ledger shape and the operation's source location. Use
implementation and test evidence to verify the live response matches the
declaration. Response headers, examples on the Response or Media Type
Object, and response links require manual inspection.

The extractor follows repository-relative Response Object, Media Type Object
and response schema references through tracked JSON and supported YAML at the
selected Git commit. `--path` filters entry documents. Dependencies may be
elsewhere in that commit, including a sibling directory. Files are read as
regular Git blobs within the existing text and size limits. Absolute or
network URIs, paths outside the repository, symlinks, schema anchors and
references using a changed base URI stay unresolved. Review those references
as well as any response parse warnings when drafting the specification.

## What evidence each element needs

- **Tags are required** on every actor, entity, screen, screen item,
  transition, state, state transition, chart step and link, feature, permission,
  sequence step, endpoint, event and job. A column needs tags only when it has
  a `meaning`; a relation needs tags or a `ref`. A tag may be a gap: a state
  that exists in the schema but whose meaning nobody recorded is drawn dotted
  with its `[G-NNN]`
- **Locations are checked**: an entity's `ref` line must mention its name, a
  column's `ref` line its name, a relation's `ref` line its `via` column, all
  at `meta.revision`. All model definition locations refer to this target
  revision. Screen implementation sources must describe the target UI.
  In a two-revision ledger, required model tags cannot all derive solely
  from base files. Cite the current behaviour or record a gap
- **The style follows the tags**: any conflict draws it red; otherwise any
  `stated` or `pinned` claim draws it solid; otherwise an `implemented` or
  `inferred` claim draws it dashed amber; only gaps draw it dotted grey
- **Claims behind generated documents** use that document's name as `doc`
  (`database`, `screens`, `api` and so on) and are tagged by the element that cites them. A claim that
  belongs to a hand-written document (`data-model`, `requirements`) is still
  tagged there too
- **Coverage**: an entity covers the inventory item of the same table or
  model automatically; screens, endpoints, events and jobs cover inventory
  items through `covers`

## Building the model

1. `python3 scripts/schema.py <checkout> --rev <sha> --out <scratch>/schema.json`
   extracts tables, columns and references from SQL DDL (CREATE TABLE, ALTER
   TABLE ADD and DROP COLUMN, DROP TABLE, in path order), Prisma, Rails
   (`schema.rb`, migrations), Django, SQLAlchemy and TypeORM.
   `CREATE TABLE IF NOT EXISTS` leaves an existing table's definition intact.
   SQL names retain their explicit schema components, including quoted ones;
   `sales.orders` and `"sales.orders"` are different names. The inventory and
   definition checks use the same identity. Quoted case is preserved because
   no database dialect is selected. A missing exact table or an unsupported
   table statement warns; default schemas and `search_path` are not inferred.
   An explicit `DROP COLUMN ... CASCADE` removes recorded foreign-key
   dependencies on that column, including the referencing columns' FK markers.
   Without `CASCADE`, a drop with recorded inbound dependencies warns and is
   left unapplied. Review session-dependent migrations and other dependency
   kinds against the database; the extractor is not a SQL execution engine.
   Merge it, then fill each entity's `label`, `description` and `tags`, and each
   column's `meaning` and `tags` where a source records one. Correct a
   relation's `kind` where it is not many-to-one. ORMs it does not read are
   entered by hand from their model or migration files, with the same `ref` rule
2. Screens come from the inventory's `screen` items and the router: one
   screen per page a user can reach, with its items read from the template
   (labels, inputs and their validation, buttons, messages). Transitions come
   from links, redirects and navigation calls; record the trigger in the user's
   terms ("presses Send"), not the handler's name
3. State machines come from status columns, enums and the code that changes
   them; the states the schema allows but no code reaches are gaps
4. Actors come from the requirements' actors and the outbound integrations
   (payment, mail, storage, identity providers)
5. `python3 scripts/apispec.py <checkout> --rev <sha> --out <scratch>/api.json`
   extracts endpoints from OpenAPI (JSON or YAML), GraphQL and protobuf.
   OpenAPI scalar and array request bodies use a `$` row for the entire body,
   with its type and required flag. Review the [response bodies](#response-bodies)
   against the implementation, and record evidence gaps for unresolved
   references. GraphQL descriptions and protobuf comments
   or string literals do not define operations. Add tags, translate summaries
   if needed, and add by hand every route the
   inventory lists that the definition lacks: a route missing from the API
   definition is itself a gap
6. Features come from the requirements: one per `FR-NN`, linked to the screens,
   endpoints and flows that carry it, with the tables it creates, reads,
   updates or deletes (read from the code it reaches). Permissions come from
   authorisation checks, route guards and the stated roles; a role nobody
   recorded is a gap, not an `allow`
7. Sequences come from the flows that cross components (a request through the
   API, the database and a message bus); events from publish and subscribe
   calls and listeners; jobs from schedulers (cron, `@Scheduled`, job classes,
   task queues). The inventory lists candidates for both

Then `scripts/ledger.py render <out>` draws and writes everything, and
`scripts/ledger.py check <out>` gates it with the rest.

## Example fragment

```json
{
  "actors": [
    {"id": "A-001", "name": "経理担当者", "kind": "person", "interaction": "請求書を作成・送付する", "tags": ["C-001"]},
    {"id": "A-002", "name": "顧客", "kind": "external", "interaction": "送付された請求書を受け取る", "tags": ["C-002"]}
  ],
  "screens": [
    {"id": "V-001", "name": "請求書一覧", "route": "/invoices", "purpose": "請求書を状態ごとに確認する",
     "sources": ["S-021"], "tags": ["C-030"], "covers": ["I-007"],
     "items": [{"name": "状態", "kind": "display", "spec": "下書き・送付済み", "tags": ["C-031"]}]}
  ],
  "transitions": [
    {"id": "T-001", "from": null, "to": "V-001", "trigger": "ログイン後", "tags": ["C-032"]}
  ],
  "machines": [
    {"id": "M-001", "name": "請求書", "entity": "E-001",
     "states": [{"name": "draft", "label": "下書き", "tags": ["C-014"]}, {"name": "void", "label": "無効", "tags": ["G-001"]}],
     "transitions": [{"from": "[*]", "to": "draft", "event": "作成", "tags": ["C-014"]}]}
  ]
}
```

Tags are bare ids; the `?` of an implemented or inferred claim is added when
rendered, from the claim's grade.
