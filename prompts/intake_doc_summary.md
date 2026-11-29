You are cataloguing one document from a knowledge folder that will back an AI assistant.

Document name: {{name}}
Headings found in it:
{{headings}}

Excerpt (beginning and samples from the middle):
"""
{{excerpt}}
"""

Return JSON:
{
  "summary": "2-3 sentences: what this document is and who it is for",
  "topics": ["8-15 short topics a reader could actually get answers about from THIS document"],
  "kind_of_facts": ["e.g. durations, amounts, procedures, eligibility rules, contacts, part numbers"]
}
Only list topics the excerpt really supports. Do not guess topics from the file name.
