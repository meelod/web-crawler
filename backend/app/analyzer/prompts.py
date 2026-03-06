SEED_ANALYSIS_PROMPT = """You are a document classification expert. Analyze this document and extract information about the recurring publication series it belongs to.

{context}

Respond with ONLY a valid JSON object (no markdown formatting, no code blocks):
{{
  "series_name": "The official name of the recurring publication series",
  "publisher": "The organization that publishes this",
  "document_type": "Type of document (annual report, monthly review, quarterly outlook, etc.)",
  "recurrence": "How often it is published (annual, monthly, quarterly, one-time, etc.)",
  "key_topics": ["List of 3-5 key distinguishing topics covered in this series"],
  "naming_patterns": ["Known naming patterns for this series, e.g., 'Monthly Energy Review - [Month] [Year]'"],
  "date_of_seed": "The publication date of this specific document (YYYY-MM-DD or YYYY or null)"
}}"""

SEED_CONTEXT_WITH_TITLE = """The document was found at: {url}
A title hint was provided: "{title}"
"""

SEED_CONTEXT_NO_TITLE = """The document was found at: {url}"""

SEED_CONTEXT_PAGE = """This is a web page (not a PDF) that contains or links to the document.
Page URL: {url}
{title_context}
Page content (first 3000 chars):
{page_text}
"""

BATCH_MATCH_PROMPT = """You are a document classification expert. I'm looking for all COMPLETE editions of a specific recurring publication series.

The series I'm looking for:
- Series name: {series_name}
- Publisher: {publisher}
- Type: {document_type}
- Recurrence: {recurrence}
- Key topics: {key_topics}
- Known naming patterns: {naming_patterns}

IMPORTANT: I want ONLY complete/full editions of this publication. Do NOT match:
- Individual sections, chapters, or tables from a larger document (e.g., "Section 1", "Table 3")
- Supplementary materials, charts, graphs, or appendices
- ZIP files, data files, or spreadsheets
- Related but different publications

For each of the following candidate links, determine if it likely points to a COMPLETE edition of this same series. Use the context (including nearby headings) to help determine what the link represents. Consider that naming may change across years (e.g., "2024: A Year of Renewal" and "2025: A Year of Transformation" could both be annual reports from the same series).

Candidates:
{candidates}

Respond with ONLY a valid JSON array (no markdown, no code blocks). For each candidate, include:
[
  {{
    "index": 0,
    "is_match": true/false,
    "confidence": 0.0 to 1.0,
    "title": "inferred document title with edition/date info",
    "date": "YYYY or YYYY-MM or null",
    "reasoning": "brief explanation"
  }},
  ...
]"""
