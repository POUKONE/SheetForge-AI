# SheetForge AI

## Elevator pitch
Turn Excel into a local app you control. Review the fields and rules, then ask which site drove a change and check the answer against the original numbers.

## Inspiration
A founder monitoring two sites receives a workbook with readings on one sheet and regions on another. Which region needs attention? The steepest percentage drop and the biggest contribution to a decline can point to different places.

## What it does
SheetForge proposes a local operations app from an Excel workbook. The founder reviews relationships, excludes unnecessary columns, chooses a metric and controls editing. After approval, the app provides an overview, deeper analysis, searchable records and a conversational assistant.

In our synthetic example, the South fell from 30 to 10, a 66.67% decline. The North fell from 50 to 20, a 60% decline. Yet North accounts for 30 of the 50 units lost overall. A founder investigating total impact might start there. Neither result explains the cause.

## How we built it
React and FastAPI handle the workbook and review flow. Python checks proposed relationships and calculates results with SQL. Local Qwen2.5 7B through Ollama helps interpret the workbook and select useful observations. An approved configuration creates a separate SQLite app. The original workbook remains intact.

## Challenges and lessons
A site identifier can occur many times because one row represents a reading. Counting rows as sites would be misleading. A second challenge was preserving both periods when someone asks for an explanation. SheetForge recomputes the comparison from the current data and reports the limits of the evidence.

## Human judgment
The founder chooses what to include, what to aggregate and whether the app link should allow edits. The server rejects unapproved creation. The founder decides whether the evidence warrants investigation.

## Time saved
For one recurring review we estimate about 150 seconds manually versus 80 seconds assisted, including verification. The four API responses took 4.51 seconds in one warm run. Human task durations remain estimates. See docs/evidence.md for assumptions and a repeatable timing protocol.

## AI disclosure and responsible use
Our demo uses open-weight Qwen2.5 7B locally, with no paid runtime API. OpenAI ChatGPT and Codex assisted development. Four demo questions used one inference call and 453 tokens, excluding discovery and warm-up. The synthetic demo contains no real customer data. Keep the local app link private. Missing data, ambiguous relationships and unsupported formulas can distort results. Check the source rows before acting.

## Try it
https://github.com/POUKONE/SheetForge-AI

The README includes installation, a synthetic workbook generator and checks. See docs/architecture.png and docs/evidence.md for the architecture and complete disclosure.

## What's next
Measure end-to-end time with founders on unfamiliar workbooks and improve how the assistant selects relevant comparison measures.
