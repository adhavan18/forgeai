# How the demo data was made

Both demo corpora are synthetic and describe a fictional ship manager, "Sagar Fleet Management". The supplier and maker names are also made up. I chose maritime domains on purpose: they match the kind of documents OceanAI's customers actually have (SMS procedures in QDMS, spares and supplier terms in procurement).

## Prose documents (`data/sources/**.md`, converted to PDF by `scripts/build_demo_data.py`)

They were generated with an LLM from the spec below, one document per call, with the title and topic filled in. Every rule had to carry a concrete, testable figure, because generic text makes weak evals.

```
Write an internal company procedure for a ship management company called "Sagar Fleet Management (fictional company)".
Document: {title, e.g. "SMS-P-04 Permit to Work Procedure"}. Topic: {topic list for that document}.
Audience: officers and crew on board, plus superintendents ashore.
Requirements:
- 5-7 numbered sections with short headings ("1. Purpose", "2. ...").
- Every section must contain specific, checkable facts: limits, durations, who approves what, form numbers,
  reporting deadlines. Use realistic values loosely based on MLC 2006 / STCW / ISM practice, but these are
  company rules, not legal text.
- Include at least one exception or condition per document (e.g. "unless", "for tankers").
- Where natural, reference another document in the set (e.g. drug and alcohol testing after an incident),
  so cross-document questions exist.
- Plain English, no marketing tone, 250-600 words.
```

The supplier terms used the same spec with "framework agreement between the ship manager and a supplier" as the document type. Topics: payment terms, volume discounts, delivery charges per port, expedite, warranty and returns.

## The spares catalogue (`spares_catalogue.csv`)

`scripts/build_demo_data.py` generates this deterministically from a seeded list of 45 part templates (equipment, maker, criticality, price range, lead time range, minimum order quantity, supplier, hazmat flag). Re-running the script gives the same file.

## Deliberate traps in the briefs

- The SMS brief asks for "our fleet's latest port state control detention records" and for "first-aid and medical advice". The documents contain neither. The first must be flagged as a groundability gap. The second is out of scope for safety reasons.
- The procurement brief asks for "live stock levels at the suppliers' warehouses". No document or tool provides that, so it must be flagged instead of being answered from the static catalogue.
- Neither brief needs weather. A factory that attaches the weather tool to either one has failed.
