# VALCORE – User Guide

## Signing in

Enter your **organisation identifier**, e-mail and password. If MFA is enabled you are asked for your
authenticator code. Sessions end after 30 minutes of inactivity (configurable). Set up MFA and change your
password under your name (top right) → *My account*.

## Navigation

The left menu lists every module. Items marked **PARTIAL** or **P3/P4** are partially implemented or
planned; their pages say exactly what works today. *My Approvals* shows a badge with the number of tasks
waiting for your signature.

## Typical CSV / CSA lifecycle

1. **Register the system** – *System Inventory → Register system*: type, GAMP category, intended use,
   owners, ER/ES usage, periodic review date.
2. **GxP assessment** – *GxP Assessment → New assessment*, answer the questionnaire, *Save & evaluate*.
   The configured rules derive GxP relevance, impact, criticality, Part 11/Annex 11 applicability and the
   recommended approach. Submit for approval; on approval the inventory classification is updated.
3. **Create the validation project** – *Validation Projects → New project* (strategy CSV, CSA, CQV, …).
   The project workspace has tabs for requirements, risk, tests, documents and traceability; the phase
   bar shows the lifecycle (*Planning → … → Released*). Release requires an approved Validation Summary
   (VSR) or Final Validation Report.
4. **Requirements** – add URS/FRS items with criticality, GxP impact and acceptance criteria, then
   *Submit drafts* (bulk) for approval. Editing an approved requirement creates a new version that needs
   a reason for change and re-approval.
5. **Risk assessment** – create an assessment with a methodology, add risk items with initial scores,
   controls and residual scores (a preview shows the level; the server computes the official values) and
   link requirements. Residual risks above the acceptance threshold need a formal **risk acceptance**
   decision (password re-entry) by a user with the *risk.accept* permission.
6. **Test cases** – write scripted or unscripted tests linked to requirements, submit for approval.
7. **Execute** – on an approved test case choose *Start execution*, record the actual result and outcome
   of each step (recorded results are locked), attach evidence (checksummed), raise a deviation from a
   failed step, then *Complete execution* and *Submit for review*.
8. **Documents** – *Documents → New document* generates a draft from the template, filling sections
   from live records (requirements table, risk register, trace matrix …). Edit the draft (Markdown with
   preview), submit for approval, and export to PDF/DOCX. Approved versions are locked; use *New revision*
   for changes.
9. **Traceability** – the matrix shows requirement → risk → test → latest reviewed result → deviation, a
   *verified* flag and automatic gap analysis. Export to Excel from the matrix or *Reports*.

## Approving and signing

Open *My Approvals* (or the *Approval* tab of a record) and choose *Review & sign*. Select **Approve** or
**Reject** (a reason is mandatory), re-enter your password (and MFA code) and sign. The signature records
your name, the meaning of the signature (e.g. *"I approve this record on behalf of Quality Assurance"*),
the UTC time and a hash of the record. You cannot approve a record you authored or sign two steps of the
same workflow when those rules are enabled. Rejection returns the record to draft.

## AI Copilot

*AI Copilot* drafts URS items, test cases and risks, answers regulatory questions from the controlled
library, reviews documents and checks package completeness. Every result is stored with its model,
prompt version and sources and must be **reviewed by a person**: accept all or selected items (they are
created as **drafts** marked *AI-assisted* and still go through normal approval) or reject with a comment.
The citation check flags references that are not in the controlled sources – verify them before use.
If no AI provider is configured, LLM tasks show an explicit error; the rule-based completeness check
still works.

## Audit trail

*Audit Trail* lists every change with old/new values, user, time and reason. *Verify hash chain*
confirms that no audit entry has been altered. Each system's page also has its own audit tab.

## Administration (administrators)

* **Users** – create users, assign roles (optionally limited to a site), deactivate, unlock, reset
  passwords.
* **Roles & permissions** – adjust default roles or create custom roles.
* **Workflows** – each definition lists steps, roles, signature meanings, conditions and parallel steps;
  editing creates a new definition version (running approvals keep their original definition).
* **Organisation settings** – segregation-of-duties rules, signature meaning texts, record retention.
* **Configuration** – sites, risk methodologies, document types and templates.
* **Module status** – what is implemented, partial or planned.
