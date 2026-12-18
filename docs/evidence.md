# Evidence and limitations

## Time saved
Task for a founder reviewing two sites. Starting with an existing workbook, compare the South between January and February and identify the biggest contributor to the total drop. End with a checked answer. This benchmark excludes creating the app, installation and the model download.

| Work | Manual estimate | Assisted estimate |
|---|---:|---:|
| Look up sites and prepare filters or open the existing app | 45 s | 10 s |
| Compute monthly totals and shares or enter four questions | 70 s | 35 s |
| Wait for the four responses | — | 4.51 s measured |
| Check the source rows and interpretation | 35 s | 30 s |
| Total | 150 s | 79.51 s |

Estimated saving per review is about 70 seconds, or 47%. The estimates are assumptions for a founder unfamiliar with the workbook. A skilled spreadsheet user might be faster manually on four rows. Only the API waits were timed, on the original synthetic workbook. The separate warm-up adds 2.40 s if repeated. No claim about performance on large workbooks follows from this example.

To measure human time, give two people equivalent unseen workbooks, alternate method order and record elapsed time through verification. Require the correct totals, denominator, contribution and one limitation. Report median times and failures separately. Do not equate server latency with human time saved.

## AI disclosure
- Runtime provider and model — Qwen Team, open-weight Qwen2.5 7B via local Ollama, tag qwen2.5:7b. No hosted inference, paid API plan or keys in this configuration. Qwen2.5 3B was also used in development and is the configurable local default. The recorded V6.5 check used 7B.
- Qwen suggests workbook context, can propose structured plans and selects evidence or questions. Python checks plans and computes numbers. No model approval can substitute for the founder’s approval.
- Recorded V6.5 four-question verifier log provided by the team. The first three responses took 0.30, 0.06 and 0.09 seconds with no AI calls. The explanation took 4.06 seconds, one call and 453 tokens. Optional preloading added one call, 34 input and 3 output tokens. Total with warm-up was 490 tokens across two calls. This excludes discovery.
- Budget for a similar full run with one discovery call, four questions and warm-up is roughly three calls and 1,270 tokens, using a separate earlier 780-token discovery example. This is an estimate. Retries, new uploads, other questions and optional analysis can increase usage.
- Development assistance — OpenAI ChatGPT and Codex helped design, write, debug, test and document the project. ChatGPT Plus was used for development only. No OpenAI inference is required at runtime. Development tools also include VS Code and GitHub. Application stack includes React, Vite, TypeScript, FastAPI, openpyxl, pandas, SQLite and DuckDB where available.

## Human judgment
The founder selects sheets, fields, aggregations and editing permissions. A schema match cannot decide whether summing a measure makes business sense. The server rejects unapproved creation with HTTP 409. An automated test checks that no database is created on rejection. Users review edits before saving. The assistant does not execute operational decisions.

## Responsible AI
The demo uses invented site codes, regions and monthly measurements. The original workbook is separate from the local SQLite copy under ~/.sheetforge/apps by default. Local model inputs can include schema, examples, questions and selected facts. Avoid sensitive data. The private URL grants access to the selected records. Hide it in recordings and never publish it. This prototype is intended for local use, without multi-user authorization or a production security audit.

A matching key can be coincidental. Missing sites, incomplete periods and duplicate readings can bias comparisons. Some formulas are frozen or unresolved. Peer comparisons require matching groups. The first extra eligible measure can be irrelevant. An anomaly flag requires at least eight earlier months and can reflect seasonality. Qwen may time out or select an unhelpful observation. Check the displayed origin and the underlying records. One observation per month cannot establish why usage fell.
