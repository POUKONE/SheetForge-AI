# SheetForge AI
Turn an Excel workbook into a local operations app. Review the fields, metric and editing permissions before anything is saved. Ask follow-up questions across linked sheets.

[Architecture](docs/architecture.png) · [AI disclosure, time and limits](docs/evidence.md) · [Demo and Devpost copy](docs/devpost.md)

## Run V6.5 for free
Use Python 3.12, Node.js 24 with npm, Git and a running local Ollama installation. The tested laptop used about 16 GB of RAM and a 4 GB RTX 3050 with CPU offload. Allow space for the model download and dependencies. No paid API or subscription. Accounts need a free Supabase project (see **Accounts** below). The interface is primarily French.

From Windows PowerShell, start with a clean clone. If already in the project, skip the first two commands. Keep the server on loopback.

~~~powershell
git clone https://github.com/POUKONE/SheetForge-AI.git
Set-Location SheetForge-AI
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
ollama pull qwen2.5:7b
$env:OLLAMA_MODEL="qwen2.5:7b"
.\.venv\Scripts\python.exe demo_v6.py
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
~~~

Keep that terminal open. From the project root in another PowerShell terminal run

~~~powershell
npm --prefix frontend ci
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
~~~

Open http://127.0.0.1:5173 and check http://127.0.0.1:8000/health if the UI cannot connect. The generator prints the workbook path in your home directory. It will not overwrite an existing demo. If Ollama is already listening on port 11434, use that instance. Set the model in the server terminal before startup, otherwise the code defaults to qwen2.5:3b. No paid fallback is required.

## Accounts
[Supabase Auth](https://supabase.com/docs/guides/auth) handles sign-up, passwords, confirmation and reset e-mails. Analyzing a workbook, using the assistant, and creating or opening an app all require an account. The backend checks each Supabase token with the project's public key and keeps only the owner of each app. By default, workbooks and app data are not sent to Supabase (see **Where the apps are stored**).

One-time setup:

1. Create a Supabase project. Under **Settings > JWT Keys**, make sure the current key is asymmetric (ES256). Tokens signed with the legacy shared secret are refused.
2. Under **Authentication > URL Configuration**, set the site URL and add `http://127.0.0.1:5173/` and `http://localhost:5173/` to the redirect URLs. Add the public address before launch.
3. Set the minimum password length to 10 in the e-mail provider settings, to match the form.
4. Copy `.env.example` to `.env` and `frontend/.env.example` to `frontend/.env.local`, then fill in the project URL and the publishable key. Never put a secret key in the frontend.
5. Before launch, configure a custom SMTP server. Supabase's built-in sender is for trials and limited to 2 e-mails per hour.

6. Run [docs/supabase_delete_account.sql](docs/supabase_delete_account.sql) once in the Supabase SQL Editor. It lets signed-in users close their own account, without a secret key on the server. Until then, **Supprimer mon compte** says that it is not available and deletes nothing.

**Mes applications > Supprimer mon compte** asks for the password, then deletes the user's apps and records, their usage counters, the workbooks kept in memory, and the Supabase account. The AI calls of the day stay counted without the user's identifier. Your own backups are not changed: remove the data from them too, and set how long you keep them. Data already sent to Google follows Google's own retention.

Each account can keep `SHEETFORGE_APPS_LIMIT` apps (20 by default), analyze `SHEETFORGE_IMPORTS_DAILY_LIMIT` workbooks per UTC day (100), and send `SHEETFORGE_REQUESTS_PER_MINUTE` requests that read a workbook (60). Each edit in the preparation screen and each refresh of an app's chat counts as one analysis. These limits do not stop someone who creates many accounts: also limit sign-ups in Supabase and requests per address at the host.

With local storage, app ownership is in `~/.sheetforge/owners.sqlite3` (`SHEETFORGE_OWNERS_DB` to move it). Back it up together with `~/.sheetforge/apps`. An app created before accounts existed offers **Rattacher à mon compte** when a signed-in user opens its link. In production, set `SHEETFORGE_ORIGINS` to the frontend address and `VITE_API_URL` to the backend address.

## Where the apps are stored
`SHEETFORGE_STORAGE` in `.env` selects the place for the whole server. Restart the backend after a change.

- `local` (default): SQLite files in `~/.sheetforge`. Back them up yourself.
- `supabase`: apps, owners and usage counters go to the PostgreSQL database of your Supabase project, and nothing is written on the server's disk. Use it with a host that erases its disk.

To use Supabase:

1. Run [docs/supabase_storage.sql](docs/supabase_storage.sql) in the Supabase SQL Editor. It can be run again without losing data.
2. Under **Settings > API Keys**, create a secret key (`sb_secret_...`). It can read and change every app: put it only in the backend's `.env` or in the host's secret settings, never in the frontend, a chat or Git.
3. Set `SHEETFORGE_STORAGE=supabase` and `SUPABASE_SECRET_KEY`, then restart.

Each app is one compressed snapshot. The 9,220-row test workbook takes about 0.4 MB. Every change sends the whole snapshot, and is refused if the app was changed elsewhere in the meantime. Existing local apps are not transferred: they stay on the disk and come back with `SHEETFORGE_STORAGE=local`. The free Supabase plan has no backups (see below) and pauses a project after a week without activity.

### Back up and restore
The free plan keeps no backup, so make your own. These commands read `SUPABASE_URL` and `SUPABASE_SECRET_KEY` from `.env`. If you installed `docs/supabase_storage.sql` before this script existed, run it again.

~~~powershell
.\.venv\Scripts\python.exe sauvegarde.py
.\.venv\Scripts\python.exe sauvegarde.py --verifier FICHIER.zip
.\.venv\Scripts\python.exe sauvegarde.py --restaurer FICHIER.zip
.\.venv\Scripts\python.exe sauvegarde.py --restaurer FICHIER.zip --confirmer
~~~

The first one writes a checked ZIP file in `~/.sheetforge/sauvegardes` (`--dossier` to change it), with one SQLite file per app. The third shows what would come back and writes nothing. Restoring adds missing apps and never changes an existing one. `--application CODE` restores a single app.

- Apps whose account was deleted do not come back. Apps that their owner deleted while keeping the account do: check the list first.
- Accounts and passwords are not in the backup. In a new Supabase project, users sign up again with the same e-mail, then you run the restore again: a confirmed address finds its apps.
- The usage counters of the day are not saved.
- The file contains the users' data and e-mails, without encryption. Keep a copy off this computer, in a safe place, and delete old backups: a deleted account stays in them.

The tests use a Python stand-in for Supabase. To run them against the real SQL file, follow the header of [storage_server.mjs](backend/tests/storage_server.mjs), then set `SHEETFORGE_TEST_STORAGE=http://127.0.0.1:8030` and run `backend/tests/test_cloud.py` and `backend/tests/test_backup.py`.

## Choosing the AI
`SHEETFORGE_AI` in `.env` selects the model for the whole server. Restart the backend after a change.

- `qwen` (default): local Qwen through Ollama. Nothing leaves the machine, and calls are not limited.
- `gemini`: reads the whole workbook once to understand the business, then plans questions and writes the answers. Uses Gemini 3.5 Flash-Lite, with `GEMINI_API_KEY` in `.env`. Each account gets `SHEETFORGE_AI_DAILY_LIMIT` calls per UTC day (50 by default). All accounts together get `SHEETFORGE_AI_TOTAL_LIMIT` calls (200 by default). This limits the number of calls, not an amount of money: also set a budget at Google before using a paid plan. Calls that Gemini refuses are not counted. Direct calculations keep working when either limit is reached.

With Gemini, the content of the workbook, the questions and the computed results are sent to Google as text. Values are hidden for columns whose title names a person, a contact, a comment or a secret. This relies on column titles only, and a name typed in a question is sent. Above about 150,000 characters, small sheets are still sent whole. Large ones are sent as evenly spread rows, with a summary of each column computed from all rows, and the interface shows how many rows were read. A larger reading makes the free Gemini plan refuse the next questions for a while. With a paid plan, `SHEETFORGE_READING_CHARS` can raise it up to 400,000. A question usually takes two calls: one to plan it and one to write the answer. A refused text is rewritten once, which takes one more call.

Python checks the numbers, months, units and direction in each written answer. If one is not in the computed result, SheetForge shows the calculated result without the written text. Google may review data sent through its free tier, so keep it for demos with fictional data. Real users in the EEA, Switzerland or the UK require the paid service. In both cases Python checks the plan and computes every figure.

## Judge walkthrough
1. Upload SheetForge_Demo_V6.xlsx, then sign in or create an account when asked. Expand **Lecture métier**. Two sites have four readings. Site_ID repeats and points to Sites.Code_Site.
2. Select **Continuer vers l’analyse**, then **Préparer mon application**. Name it Energy Monitor. Keep original module names. In Sites retain Code_Site and Region only. In Releves keep all five fields. Choose Somme, Energie and Alerte for the chart. Keep editing disabled.
3. Review the summary and the alert rule. The creation button stays disabled until you check **J’ai vérifié…**. Approve, create and open the app.
4. Open Releves with no filters. Expect 110 across four rows. Compare **Vue d’ensemble** with **Analyses** and inspect **Fiches**. Open the assistant. It reads all selected modules, independently of dashboard filters.
5. Ask these in order, in one chat.

| Question | Check |
|---|---|
| Quelle est la somme de l’énergie pour le Nord en janvier 2026 ? | 50 |
| Et pour le Sud ? | 30 |
| Compare avec février | 10, down 20 or 66.67% |
| Explique ce résultat | North fell by 30 of the total 50. Its share was 60%. |

## Reproduce the checks
From a third PowerShell terminal at the root, run the first command for automated checks. The second requires both local servers for FastAPI and Ollama, and signs in through Supabase with your e-mail and password (or reads `SHEETFORGE_EMAIL` and `SHEETFORGE_PASSWORD`). It tests the original fixture, while test_demo65 exercises the generated SQLite export without calling a model.

~~~powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_demo65.py backend/tests/test_context65.py -q
$env:OLLAMA_MODEL="qwen2.5:7b"
.\.venv\Scripts\python.exe verifier_qwen_v65.py --preparer
~~~

The workbook is synthetic. Use the delete control after the demo to remove the generated local app. Delete any exported copies separately.
