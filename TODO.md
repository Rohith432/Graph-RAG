# To do

Most useful first.

1. **Test a live provider.** Try one key on a few documents, check the request formats, then measure tokens, cost and answer quality.
   Two Gemini model ids are guesses, and OpenRouter needs model names set.
2. **Have a person check the gold answers**, at least a sample.
3. Give extractors the document title, so "we" and slide bullets can be attributed.
4. Limit memory for Office, HTML and XML files as is done for PDFs.
5. Build and run the Docker image.
6. Choose a licence.
7. Update Pillow when CVE-2026-137940 has a fix (the affected function is not used).
8. Hidden documents can influence how visible names are merged. Use separate data folders where that matters.
