You are choosing tools for an AI assistant from a fixed registry. Attaching a tool the assistant does not need is a
defect (it widens the attack surface and confuses a small model), so attach the minimum.

REQUIREMENTS (topics have ids):
{{requirements}}

TOOL REGISTRY:
{{registry}}

For every tool you attach, list the requirement ids it serves and one sentence on why the documents alone are not
enough. For every tool you do not attach, give a one-line reason.

Return JSON:
{"attach": [{"name": "...", "requirement_ids": ["R1"], "reason": "..."}],
 "skip": [{"name": "...", "reason": "..."}]}
