# API guide

[Back to Novad](../README.md)

Use [Swagger UI](http://localhost:8000/docs) for the full request/response schemas. Authentication uses a session cookie, not a bearer token. Most application routes require login; there is no public registration route.

| Route | Purpose |
| --- | --- |
| `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout` | Create, inspect, and end an authenticated session |
| `POST /api/documents/upload`, `GET /api/documents` | Upload a PDF and list the current user's documents (each has `tags` and `doc_type`: contract, addendum, act, invoice, power_of_attorney, claim, other, unknown) |
| `GET /api/documents/{id}`, `POST /api/documents/{id}/analyze` | Inspect processing status or queue extraction again |
| `POST /api/documents/{id}/ask` | Local Q&A, analysis, or suggestions |
| `POST /api/documents/{id}/summarize`, `/content-review`, `/layout-review` | Summary, text review, or sampled page-image review |
| `GET /api/documents/{id}/review` | Deterministic pre-signing contract check (`ContractReview`: `kind`, `findings`, `checks`; no AI) |
| `GET /api/documents/{id}/download`, `DELETE /api/documents/{id}` | Download or delete a document |
| `PATCH /api/documents/{id}` | Rename a document or replace its tags (`DocumentUpdate`: `filename`, `tags`; max 12 tags of 40 chars) |
| `GET /api/documents/search?q=` | Case-insensitive search in the extracted text of the user's processed documents (`document_id`, `filename`, `snippet`, `match_count`) |
| `GET /api/documents/{id}/pages`, `GET /api/documents/{id}/pages/{n}` | Page count and extracted text per page; PNG of one page of the original PDF |
| `POST /api/documents/{id}/locate` | Find a quote on the original PDF (`quote`, `page` → `page`, `matched`, `rects` relative to the page 0..1); used to highlight citations |
| `POST /api/library/ask` | Cross-document Q&A over processed documents (`LibraryAskRequest`: `question`, `history`, `document_ids`, `pseudonymize` → `LibraryAskResponse`) |
| `POST /api/library/pseudonymize/{document_id}` | Replace PII in a processed document with consistent placeholders (`PseudonymizedDocument`: `text`, `mapping`, `entity_count`, `categories`) |
| `POST /api/library/restore` | Restore original values in text from a pseudonymization mapping (`RestoreRequest`: `text`, `mapping` → `RestoredText`) |
| `GET /api/cases`, `POST /api/cases` | List user's cases (`list[CaseSummary]`) or create a case (`CaseCreate`: `name` → `CaseDetail`) |
| `GET /api/cases/{id}`, `DELETE /api/cases/{id}` | Inspect case details (`CaseDetail`: documents, `parties`, `facts`, `timeline`, `contradictions`) or delete a case |
| `POST /api/cases/{id}/documents`, `DELETE /api/cases/{id}/documents/{document_id}` | Attach (`CaseDocumentAdd`: `document_id`) or detach a document from a case |
| `POST /api/cases/{id}/documents/{document_id}/extract` | Extract key contract terms (`CaseFactRead[]`) from a processed case document and return updated `CaseDetail` |
| `POST /api/cases/{id}/ask` | Case-scoped Q&A over documents in the case (`LibraryAskRequest` → `LibraryAskResponse`) |
| `GET /api/dashboard/summary` | Aggregate document metrics for the signed-in user |
| `POST /api/feedback`, `GET /api/feedback`, `DELETE /api/feedback/{id}` | Verdict on an AI answer (`scope`: document_chat, library, case; `verdict`: wrong, helpful; question, answer, comment). Deleted together with the documents and cases it came from |
| `POST /api/tools/compress`, `/word-to-pdf`, `/pdf-to-word` | Queue local conversion or compression jobs |
| `POST /api/tools/redaction/preview`, `/api/tools/jobs/{id}/apply-redaction` | Preview findings and apply confirmed regions |
| `GET /api/tools/jobs`, `GET /api/tools/artifacts` | Tool history, results, and protected artifacts |
| `POST /api/ai/jobs`, `GET /api/ai/jobs/{id}` | Queue and inspect protected-document AI analysis |
| `POST /api/ai/jobs/{id}/cancel`, `DELETE /api/ai/jobs/{id}/remote-file` | Cancel analysis or request provider-file deletion |

<details>
<summary>PowerShell example: authenticate, list documents, and ask a question</summary>

Run this after uploading and processing a PDF through the web console. It prompts for credentials instead of putting a password in shell history.

```powershell
$credential = Get-Credential -UserName admin -Message 'Novad login'
$login = @{
    username = $credential.UserName
    password = $credential.GetNetworkCredential().Password
} | ConvertTo-Json
Invoke-RestMethod http://localhost:8000/api/auth/login -Method Post -ContentType 'application/json' -Body $login -SessionVariable novadSession
$documents = Invoke-RestMethod http://localhost:8000/api/documents -WebSession $novadSession
$documents | Select-Object id, filename, status
$documentId = Read-Host 'Enter the id of a processed PDF'
$question = @{ question = 'What is this document about?'; mode = 'question' } | ConvertTo-Json
Invoke-RestMethod "http://localhost:8000/api/documents/$documentId/ask" -Method Post -ContentType 'application/json' -Body $question -WebSession $novadSession
```

The response includes `answer`, structured `conclusions`, `limitations`, `pages_reviewed`, and `retrieval_method`. An unprocessed document returns HTTP 400 for chat.

</details>
