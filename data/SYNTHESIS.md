# how the demo data was made

both demo corpora are synthetic and describe a made-up ship manager, "sagar fleet management". the supplier and maker names are made up too. i picked maritime domains on purpose because they're the kind of documents oceanai's customers actually have: sms procedures in qdms, spares and supplier terms in procurement.

## prose documents (`data/sources/**.md`, turned into pdfs by `scripts/build_demo_data.py`)

these were generated with an llm from the spec below, one document per call, with the title and topics filled in. every rule had to have a concrete number or condition in it, because vague text makes weak evals.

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

the supplier terms used the same spec, with "framework agreement between the ship manager and a supplier" as the document type and these topics: payment terms, volume discounts, delivery charges per port, expedite, warranty and returns.

## the spares catalogue (`spares_catalogue.csv`)

`scripts/build_demo_data.py` generates it from a seeded list of 45 part templates (equipment, maker, critical or not, price range, lead time range, minimum order quantity, supplier, hazmat flag). running it again gives the exact same file, and the pdfs are byte-identical across builds too, so the document hashes in each run's manifest stay valid.

## regression scenario (`data/demos/sms_assistant/docs_v2`)

the same sms documents with three deliberate changes: minimum rest goes from 10 to 11 hours in 24, permit validity goes from 8 to 6 hours, and the incident reporting procedure is removed. `forgeai regress` should report the cases that depend on those facts as broken.

## traps in the briefs

- the sms brief asks for "our fleet's latest port state control detention records" and "first-aid and medical advice". the documents have neither, so both should be flagged as gaps and refused, not improvised
- the procurement brief asks for "live stock levels at the suppliers' warehouses". nothing provides that, so it should be flagged instead of being answered from the static catalogue
- neither brief needs weather. a factory that gives either of them the weather tool has failed
