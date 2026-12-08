"""A realistic install for search tests: about 60 skills from a dozen plugins, with descriptions and
bodies written in the style of common public skills (long bodies, code blocks with # comments, sections
deep in the file). Used by test_search_output; it is data, not a test module.
"""
import json

FENCE = "`" * 3


def code(lang, *lines):
    return FENCE + lang + "\n" + "\n".join(lines) + "\n" + FENCE


def body(*sections):
    """Markdown from (heading, text) pairs; a heading that starts with '#' keeps its own level."""
    out = []
    for head, text in sections:
        if head:
            out.append(head if head.startswith("#") else "## " + head)
        out.append(text.strip("\n"))
    return "\n\n".join(out) + "\n"


FILLER = ("Keep changes small and reviewable. Prefer explicit names, check inputs at the boundary, and "
          "write down any assumption the next reader needs. ")

PDF_BODY = body(
    ("# PDF Processing Guide", "This guide covers essential PDF processing operations using Python libraries and "
     "command-line tools."),
    ("Quick Start", code("python", "from pypdf import PdfReader, PdfWriter", "# Read a PDF", "reader = PdfReader('document.pdf')",
                         "# Count pages", "print(len(reader.pages))", "# Extract text", "text = ''",
                         "for page in reader.pages:", "    text += page.extract_text()")),
    ("Python Libraries", "### pypdf - Basic Operations\n\n#### Merge PDFs\n\n" + code(
        "python", "# Merge several files", "writer = PdfWriter()", "# Add every page", "for pdf_file in ['doc1.pdf', 'doc2.pdf']:",
        "    for page in PdfReader(pdf_file).pages:", "        writer.add_page(page)", "# Save", "writer.write(open('merged.pdf', 'wb'))")
     + "\n\n#### Split PDF\n\n" + code("python", "# One file per page", "for i, page in enumerate(reader.pages):",
                                     "    w = PdfWriter()", "    w.add_page(page)", "    # Page 2 and later", "    w.write(open(f'page_{i+1}.pdf', 'wb'))")
     + "\n\n#### Rotate Pages\n\n" + code("python", "# Rotate 90 degrees clockwise", "page.rotate(90)")),
    ("### pdfplumber - Text and Table Extraction", code(
        "python", "import pdfplumber", "# Extract text with layout", "with pdfplumber.open('document.pdf') as pdf:",
        "    for page in pdf.pages:", "        print(page.extract_text())", "# Extract tables", "        tables = page.extract_tables()",
        "# Combine all tables", "# Save to Excel", "df.to_excel('extracted_tables.xlsx', index=False)")),
    ("### reportlab - Create PDFs", code("python", "from reportlab.lib.pagesizes import letter", "# Draw a title",
                                         "c.drawString(100, 750, 'Hello World')", "# Page 2", "c.showPage()") + "\n\n" + FILLER * 3),
    ("Command-Line Tools", "### pdftotext (poppler-utils)\n\n" + code("bash", "# Extract text", "pdftotext input.pdf output.txt",
                                                                    "# Keep the layout", "pdftotext -layout input.pdf output.txt")
     + "\n\n### qpdf\n\n" + code("bash", "# Merge", "qpdf --empty --pages file1.pdf file2.pdf -- merged.pdf", "# Remove a password",
                                 "qpdf --password=mypassword --decrypt encrypted.pdf decrypted.pdf")),
    ("Common Tasks", "### Extract Text from Scanned PDFs\n\n" + code(
        "python", "# Requires: pip install pytesseract pdf2image", "import pytesseract", "from pdf2image import convert_from_path",
        "images = convert_from_path('scanned.pdf')", "for i, image in enumerate(images):",
        "    text += pytesseract.image_to_string(image)")
     + "\n\n### Add Watermark\n\nStamp every page with a watermark page.\n\n### Password Protection\n\nEncrypt a PDF with "
       "a user and an owner password."),
)

DOCX_BODY = body(
    ("# DOCX creation, editing, and analysis", "A user may ask you to create, edit, or analyze the contents of a .docx "
     "file. A .docx file is a ZIP archive containing XML files and other resources that you can read or edit."),
    ("Workflow Decision Tree", "### Reading/Analyzing Content\nUse text extraction or raw XML access.\n\n### Creating New "
     "Document\nUse docx-js.\n\n### Editing Existing Document\nUse the redlining workflow for someone else's document, and "
     "basic OOXML editing for your own."),
    ("Editing an existing Word document", "Edit tracked changes and comments in place. Minimal, precise edits keep the "
     "author's formatting. " + FILLER * 4),
    ("Converting Documents to Images", "To check the layout, convert the document to PDF and then to images:\n\n" + code(
        "bash", "soffice --headless --convert-to pdf document.docx", "pdftoppm -jpeg -r 150 document.pdf page")),
)

SECURITY_BODY = body(
    ("# Security and Hardening", "Treat every external input as hostile, every secret as sacred, and every "
     "authorization check as mandatory."),
    ("When to Use", "- Building anything that accepts user input\n- Implementing authentication or authorization\n"
     "- Storing or transmitting sensitive data\n- Integrating with external APIs or services\n" + FILLER * 3),
    ("Input Validation", "Validate at system boundaries with a schema. Reject unknown fields. " + FILLER * 3 + "\n\n" + code(
        "typescript", "const CreateUser = z.object({ email: z.string().email(), name: z.string().max(100) });")),
    ("Authentication", "Hash passwords with bcrypt or argon2, never roll your own crypto, and expire sessions. " + FILLER * 2),
    ("Secrets Management", "Keep secrets out of code and logs; load them from the environment or a vault. " + FILLER * 2),
    ("Rate Limiting", "Add rate limiting to every public endpoint and stricter limits to login and password reset, so "
     "one client cannot exhaust the service. Return 429 with a Retry-After header when the limit is hit.\n\n" + code(
         "typescript", "import rateLimit from 'express-rate-limit';",
         "app.use('/api/', rateLimit({ windowMs: 15 * 60 * 1000, max: 100 }));",
         "app.use('/api/auth/', rateLimit({ windowMs: 15 * 60 * 1000, max: 10 }));")),
    ("Security Headers", "Set CSP, HSTS and X-Content-Type-Options. " + FILLER),
)

SUPER_TDD_BODY = body(
    ("# Test-Driven Development (TDD)", "Write the test first. Watch it fail. Write minimal code to pass.\n\n"
     "**Core principle:** If you didn't watch the test fail, you don't know if it tests the right thing."),
    ("The Iron Law", "NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST. Wrote code before the test? Delete it. Start over."),
    ("Red-Green-Refactor", "### RED - Write Failing Test\nWrite one minimal test showing what should happen.\n\n"
     "### GREEN - Minimal Code\nWrite the simplest code to pass the test.\n\n### REFACTOR - Clean Up\nOnly after green."),
    ("Why Order Matters", "Tests written after code pass immediately, which proves nothing. " + FILLER * 3),
)

TWILIO_RELIABILITY_BODY = body(
    ("# Twilio Reliability Patterns", "Production Twilio integrations fail in predictable ways."),
    ("Rate limits", "Twilio returns 429 when you exceed the account or number rate limit. Queue sends and back off."),
    ("Retries", "Retry 5xx and 429 responses with exponential backoff and jitter. Never retry 4xx validation errors."),
    ("Idempotency", "Use idempotency keys so a retried request does not send twice."),
)


# The body of a skill whose own body the fixture does not model: steps with no topic words, so a hit on
# it comes from its name and description.
GENERIC = body(("# %s", "Follow these steps in order."), ("Steps", "1. Read the request and the files it names.\n"
               "2. Do the work in small steps.\n3. Check the result and report what changed."))


def S(plugin, name, desc, text=None, when=None, extra=""):
    return (plugin, name, desc, text, when, extra)


SKILLS = [
    # Document skills synced from claude.ai (namespace anthropic-skills)
    S("anthropic-skills", "pdf", "Comprehensive PDF manipulation toolkit for extracting text and tables, creating new PDFs, "
      "merging/splitting documents, and handling forms. When Claude needs to fill in a PDF form or programmatically "
      "process, generate, or analyze PDF documents at scale.", PDF_BODY),
    S("anthropic-skills", "docx", "Comprehensive document creation, editing, and analysis with support for tracked changes, "
      "comments, formatting preservation, and text extraction. When Claude needs to work with professional documents "
      "(.docx files) for: (1) Creating new documents, (2) Modifying or editing content, (3) Working with tracked changes, "
      "(4) Adding comments, or any other document tasks", DOCX_BODY),
    S("anthropic-skills", "pptx", "Presentation creation, editing, and analysis. When Claude needs to work with presentations "
      "(.pptx files) for: (1) Creating new presentations, (2) Modifying or editing content, (3) Working with layouts, "
      "(4) Adding comments or speaker notes, or any other presentation tasks"),
    S("anthropic-skills", "xlsx", "Comprehensive spreadsheet creation, editing, and analysis with support for formulas, "
      "formatting, data analysis, and visualization. When Claude needs to work with spreadsheets (.xlsx, .xlsm, .csv, .tsv)"),
    S("anthropic-skills", "google-workspace", "Read and edit Google Docs, Sheets, Slides and Drive files: export a doc as "
      "PDF, edit a sheet, share a file. Use when the user names a Google Workspace document."),
    S("anthropic-skills", "skill-creator", "Guide for creating effective skills. Use when users want to create a new skill "
      "(or update an existing skill) that extends Claude's capabilities."),
    S("anthropic-skills", "canvas-design", "Create beautiful visual art in .png and .pdf documents using design philosophy. "
      "Use when the user asks to create a poster, piece of art, design, or other static piece."),
    # PDF viewer plugin
    S("pdf-viewer", "annotate", "Add highlights, comments and shapes to a PDF open in the viewer, and save the annotated copy."),
    S("pdf-viewer", "fill-form", "Fill in the form fields of a PDF in the viewer: text boxes, checkboxes and dropdowns, then "
      "save the filled PDF."),
    S("pdf-viewer", "open", "Open a PDF file or URL in the interactive viewer."),
    S("pdf-viewer", "sign", "Place a signature image or typed signature on a PDF and save the signed file."),
    S("pdf-viewer", "view-pdf", "View a PDF page by page, search its text and jump to a page."),
    # Engineering
    S("engineering", "code-review", "Review code changes for security, performance, and correctness. Trigger with a PR URL or "
      "diff, \"review this before I merge\", \"is this code safe?\", or when checking a change for N+1 queries, injection "
      "risks, missing edge cases, or error handling gaps."),
    S("engineering", "debug", "Structured debugging session: reproduce, isolate, diagnose and fix. Trigger with an error "
      "message or stack trace, \"this works in staging but not prod\", or \"something broke after the deploy\"."),
    S("engineering", "testing-strategy", "Design test strategies and test plans. Trigger with \"how should we test\", \"test "
      "strategy for\", \"write tests for\", \"test plan\", \"what tests do we need\", or when the user needs help with "
      "testing approaches, coverage targets, unit, integration and end-to-end test organization."),
    S("engineering", "deploy-checklist", "Pre-deployment verification checklist. Use when about to ship a release, deploying a "
      "change with database migrations or feature flags, verifying CI status and approvals before going to production."),
    S("engineering", "documentation", "Write and maintain technical documentation. Trigger with \"write docs for\", "
      "\"document this\", \"create a README\", \"write a runbook\", or when the user needs help with API docs."),
    S("engineering", "architecture", "Create or evaluate an architecture decision record (ADR). Use when choosing between "
      "technologies (e.g., Kafka vs SQS), documenting a design decision with trade-offs, or reviewing a system design proposal."),
    S("engineering", "system-design", "Design systems, services, and architectures. Trigger with \"design a system for\", "
      "\"how should we architect\", \"data model for\", \"API design for\", or when the user needs help with service boundaries."),
    S("engineering", "incident-response", "Run an incident response workflow: triage, communicate, and write a postmortem. "
      "Trigger with \"we have an incident\", \"production is down\", or when the user needs a status update."),
    # Product management
    S("product-management", "write-spec", "Write a feature spec or PRD from a problem statement or feature request. Trigger "
      "with \"write a spec for X\", \"turn this request into a PRD\", \"scope this feature\", or when a request needs "
      "requirements, success metrics, and a structure ready for stakeholder review.",
      body(("# Write Spec", "Turn a feature request into a spec stakeholders can review."),
           ("Review the request", "Restate the request, list open questions, and review constraints with the requester."),
           ("Review checklist", "Goals, non-goals, user stories, acceptance criteria, and a review date. Pull in data "
            "from analytics where it exists."))),
    S("product-management", "sprint-planning", "Plan a sprint: capacity, priorities, and commitments. Use when the team "
      "needs to pick work for the next iteration."),
    S("product-management", "roadmap-update", "Update a product roadmap with new priorities, dates and dependencies."),
    S("product-management", "stakeholder-update", "Write a stakeholder update on progress, risks and asks."),
    S("product-management", "synthesize-research", "Synthesize user research notes and interviews into themes and insights."),
    # Superpowers
    S("superpowers", "test-driven-development", "Use when implementing any feature or bugfix, before writing implementation "
      "code", SUPER_TDD_BODY),
    S("superpowers", "systematic-debugging", "Use when encountering any bug, test failure, or unexpected behavior, before "
      "proposing fixes"),
    S("superpowers", "requesting-code-review", "Use when completing tasks, implementing major features, or before merging "
      "to verify work meets requirements"),
    S("superpowers", "receiving-code-review", "Use when receiving code review feedback, before implementing suggestions, "
      "especially if feedback seems unclear or technically questionable"),
    S("superpowers", "writing-plans", "Use when you have a spec or requirements for a multi-step task, before touching code"),
    S("superpowers", "brainstorming", "Use before any creative work: creating features, building components, adding "
      "functionality, or modifying behavior"),
    S("superpowers", "verification-before-completion", "Use when about to claim work is complete, fixed, or passing, before "
      "committing or creating PRs: run verification commands and confirm output"),
    # Agent protocols
    S("agent-protocols", "test-driven-development", "Drives development with tests. Use when implementing any logic, fixing "
      "any bug, or changing any behavior. Use when you need to prove that code works, when a bug report arrives, or when "
      "you're about to modify existing functionality.",
      body(("# Test-Driven Development", "Write a failing test before the code that makes it pass."),
           ("The TDD Cycle", "RED: write a test that fails. GREEN: write the minimum code. REFACTOR: clean up with the "
            "tests green."), ("Test Pyramid", "Mostly small unit tests, fewer integration tests, few end-to-end tests. "
                              + FILLER * 3))),
    S("agent-protocols", "spec-driven-development", "Creates specs before coding. Use when starting a new project, feature, "
      "or significant change and no specification exists yet. Use when requirements are unclear, ambiguous, or only exist "
      "as a vague idea.",
      body(("# Spec-Driven Development", "Write the spec, then the tests, then the code. Test-driven development follows "
            "once the spec is agreed."), ("The Gated Workflow", "SPECIFY, PLAN, TASKS, IMPLEMENT. " + FILLER * 3))),
    S("agent-protocols", "code-review-and-quality", "Conducts multi-axis code review. Use before merging any change. Use when "
      "reviewing code written by yourself, another agent, or a human. Use when you need to assess code quality across "
      "multiple dimensions before it enters the main branch.",
      body(("# Code Review and Quality", "Review every change before it merges."),
           ("Review the pull request", "Read the description, then the tests, then the code. " + FILLER * 2))),
    S("agent-protocols", "security-and-hardening", "Hardens code against vulnerabilities. Use when handling user input, "
      "authentication, data storage, or external integrations. Use when building any feature that accepts untrusted data, "
      "manages user sessions, or interacts with third-party services.", SECURITY_BODY),
    S("agent-protocols", "api-and-interface-design", "Guides stable API and interface design. Use when designing APIs, module "
      "boundaries, or any public interface. Use when creating REST or GraphQL endpoints, defining type contracts between "
      "modules, or establishing boundaries between frontend and backend."),
    S("agent-protocols", "performance-optimization", "Optimizes application performance. Use when performance requirements "
      "exist, when you suspect performance regressions, or when Core Web Vitals or load times need improvement."),
    S("agent-protocols", "git-workflow-and-versioning", "Structures git workflow practices. Use when making any code change. "
      "Use when committing, branching, resolving conflicts, opening pull requests, or when you need to organize work "
      "across multiple parallel streams."),
    S("agent-protocols", "ci-cd-and-automation", "Automates CI/CD pipeline setup. Use when setting up or modifying build and "
      "deployment pipelines, quality gates, or test runners in CI."),
    S("agent-protocols", "browser-testing-with-devtools", "Tests in real browsers. Use when building or debugging anything "
      "that runs in a browser: inspect the DOM, capture console errors, analyze network requests, profile performance."),
    # Twilio
    S("twilio-developer-kit", "twilio-reliability-patterns", "Build reliable Twilio integrations: handle rate limits and 429 "
      "responses, retry with exponential backoff, make sends idempotent, and keep webhooks fast. Use when hardening a "
      "Twilio messaging or voice service for production.", TWILIO_RELIABILITY_BODY),
    S("twilio-developer-kit", "twilio-verify-send-otp", "Send and check one-time passcodes with Twilio Verify over SMS, "
      "voice, email or WhatsApp. Use when adding phone verification or two-factor login; Verify applies rate limits and "
      "fraud guard for you."),
    S("twilio-developer-kit", "twilio-migrate-messaging-to-verify", "Migrate a home-grown OTP flow built on Programmable "
      "Messaging to Twilio Verify, keeping rate limiting and delivery reporting."),
    S("twilio-developer-kit", "twilio-sms-send-message", "Send an SMS or MMS with the Twilio Messaging API from a service or "
      "script, with status callbacks."),
    S("twilio-developer-kit", "twilio-webhook-architecture", "Design Twilio webhook handlers: validate signatures, respond "
      "fast, queue slow work, and survive retries."),
    # Data and vector stores
    S("qdrant", "qdrant-scaling", "Scale a Qdrant cluster: shards, replicas, and request rate limits under heavy query load. "
      "Use when a Qdrant service needs more throughput."),
    S("qdrant", "qdrant-performance-optimization", "Tune Qdrant search speed and memory: HNSW parameters, quantization, "
      "payload indexes."),
    S("pixeltable", "pixeltable", "Build multimodal data pipelines with Pixeltable tables, computed columns and embedding "
      "indexes. Use when adding a service that stores and transforms images, video, audio or documents."),
    S("enterprise-search", "source-management", "Add and manage the sources enterprise search reads from: connect a service, "
      "set sync limits, check rate limits and errors."),
    S("databricks", "databricks-apps-python", "Build Databricks Apps in Python with Streamlit, Dash, Flask or FastAPI, and "
      "deploy them with the Databricks CLI."),
    S("roblox-dev", "roblox-datastores", "Save player data with Roblox DataStoreService: session locking, retries, and "
      "budget-aware request rate limits."),
    S("lseg", "option-vol-analysis", "Analyze option implied volatility surfaces, skew and term structure for equities and FX."),
    S("qt-development-skills", "qt-qml-test", "Write and run Qt Quick Test unit tests for QML components. Use when adding "
      "tests for QML, testing signals and properties, or writing a test first for a new component."),
    S("qt-development-skills", "qt-cpp-review", "Review Qt C++ code for ownership, signal-slot and threading mistakes. Use "
      "when reviewing a pull request that touches Qt C++."),
    S("agentic-council", "craftsman-testing-strategy", "Plan a testing strategy across unit, integration and end-to-end "
      "tests, with coverage targets and test data. Use when writing unit tests for a new module or deciding what to test."),
    S("agentic-council", "craftsman-e2e-testing", "Write end-to-end tests with Playwright or Cypress: page objects, fixtures, "
      "flaky test triage."),
]


def install(home, project):
    """Write SKILLS into a fake Claude home: one synced plugin per plugin name, claude.ai skills under
    skills/synced, all enabled by default."""
    acct = home / "plugins" / "synced" / "acct"
    plugins = sorted({s[0] for s in SKILLS} - {"anthropic-skills"})
    _write(acct / "manifest.json", json.dumps({"plugins": [{"name": p} for p in plugins]}))
    sk = home / "skills" / "synced" / "acct"
    _write(sk / "manifest.json", json.dumps({"skills": [{"skillId": s[1], "name": s[1], "source": "anthropic"}
                                                        for s in SKILLS if s[0] == "anthropic-skills"]}))
    for plugin, name, desc, text, when, extra in SKILLS:
        fm = "---\nname: %s\ndescription: %s\n%s%s---\n" % (name, json.dumps(desc), ("when_to_use: %s\n" % json.dumps(when))
                                                          if when else "", extra)
        content = fm + (text or GENERIC % name.replace("-", " ").title())
        if plugin == "anthropic-skills":
            _write(sk / name / "SKILL.md", content)
        else:
            _write(acct / plugin / ".claude-plugin" / "plugin.json", json.dumps({"name": plugin}))
            _write(acct / plugin / "skills" / name / "SKILL.md", content)
    project.mkdir(parents=True, exist_ok=True)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
