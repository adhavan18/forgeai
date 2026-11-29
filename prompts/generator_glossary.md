Users of an assistant ask questions in their own words; the documents use their own terms. Build a small query
expansion glossary so retrieval connects the two.

AUDIENCE: {{audience}}
TOPICS: {{topics}}
TERMS THAT APPEAR IN THE DOCUMENTS (sample): {{doc_terms}}

Return up to 15 entries mapping a word or abbreviation a user might type to 1-3 terms that appear in the documents.
Only include mappings where the user's word and the document term genuinely mean the same thing in this domain.
Return JSON: {"glossary": {"<user term>": ["<document term>", "..."]}}
