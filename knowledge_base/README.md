# knowledge_base/

Official documents for the Academic Query Assistant. Put files here
(PDF, DOCX, TXT, MD; sub-folders are fine) and click **Import folder** on the
Documents page (staff sign-in). Files already in the knowledge base are skipped,
so it is safe to click again after adding new files.

`manifest.json` sets the category and title of each file and lists links
(DBUU website PDFs, Google Drive files shared as "Anyone with the link") that
the app downloads during the import.

Files that are not listed in the manifest get their category from their
sub-folder name when it matches a category (for example `Notices/notice.pdf`),
otherwise "Other".

Contents (retrieved from www.dbuu.ac.in on 22 November 2026):
- `programme/` - B.Tech CSE Program Academic Information (grid) 2024-28
- `dbuu_website/` - text of official DBUU web pages (exam rules, scholarships,
  hostel, transport, library, code of conduct, grievance, anti-ragging,
  academic calendar 2026-27 key dates (transcribed from the scanned PDF),
  refund policy, placement policy, eligibility)
- links in `manifest.json` - syllabus, academic calendar (scanned, read with OCR),
  CGPA conversion, university rules and recent notices
